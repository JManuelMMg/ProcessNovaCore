"""Importar productos desde Excel o CSV.

Cada fila pasa por las mismas reglas que la pantalla de producto. Un producto que ya existe
(mismo código de barras o SKU) se actualiza; su unidad y sus existencias no se tocan.
"""
import csv
import io
import unicodedata
import zipfile

from django.db import IntegrityError, transaction

from .forms import ProductForm
from .models import Category, Product
from .services import add_stock
from .units import UNITS

MAX_ROWS = 500
MAX_BYTES = 2 * 1024 * 1024
COLUMNS = [  # (clave, encabezado de la plantilla, otros nombres que se aceptan)
    ('name', 'Nombre', ('producto', 'articulo', 'descripcion del producto')),
    ('price', 'Precio', ('precio de venta', 'precio venta')),
    ('cost', 'Costo', ('precio de compra', 'precio compra')),
    ('barcode', 'Código de barras', ('codigo barras', 'barras', 'ean', 'codigo')),
    ('sku', 'SKU', ('clave',)),
    ('category', 'Categoría', ('departamento',)),
    ('base_unit', 'Unidad', ('unidad base', 'medida')),
    ('stock', 'Existencia', ('existencias', 'stock', 'cantidad', 'inventario')),
    ('tax_rate', 'IVA %', ('iva', 'impuesto')),
]


class ImportFileError(Exception):
    pass


def _fold(text):
    text = unicodedata.normalize('NFD', str(text or ''))
    return ' '.join(''.join(c for c in text if not unicodedata.combining(c)).lower().split())


def _cell(value):
    if value is None:
        return ''
    # Excel guarda «7501000000012» como número: sin esto saldría con «.0».
    if isinstance(value, float):
        value = str(int(value)) if value.is_integer() else repr(round(value, 3))
    return str(value).strip()


def _table(uploaded):
    name = uploaded.name.lower()
    if uploaded.size > MAX_BYTES:
        raise ImportFileError('El archivo pasa de 2 MB. Divídelo en varios.')
    data = uploaded.read()
    if name.endswith('.csv'):
        try:
            text = data.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = data.decode('latin-1')  # Así guarda Excel en Windows.
        first = text.split('\n', 1)[0]
        delimiter = max((',', ';', '\t'), key=first.count)
        return csv.reader(io.StringIO(text), delimiter=delimiter)
    if not name.endswith('.xlsx'):
        raise ImportFileError('Sube un archivo de Excel (.xlsx) o CSV.')
    from openpyxl import load_workbook
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(item.file_size for item in archive.infolist()) > 20 * MAX_BYTES:
                raise ImportFileError('El archivo es demasiado grande.')
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        return book.worksheets[0].iter_rows(values_only=True)
    except ImportFileError:
        raise
    except Exception:  # Un archivo dañado puede fallar de muchas formas.
        raise ImportFileError('No se pudo leer el archivo. Guárdalo como .xlsx e inténtalo de nuevo.') from None


def read_rows(uploaded):
    """Las filas con datos, como diccionarios de texto, con su número en la hoja."""
    table = iter(_table(uploaded))
    try:
        header = next(table, None)
        names = {_fold(alias): key for key, title, aliases in COLUMNS for alias in (title, *aliases)}
        columns = {}
        for index, title in enumerate(header or ()):
            key = names.get(_fold(title))
            if key and key not in columns:
                columns[key] = index
        if 'name' not in columns or 'price' not in columns:
            raise ImportFileError('La primera fila debe tener al menos las columnas «Nombre» y «Precio».')
        rows = []
        for number, values in enumerate(table, start=2):
            row = {key: _cell(values[i]) if i < len(values) else '' for key, i in columns.items()}
            if any(row.values()):
                rows.append({'row': number, **row})
                if len(rows) > MAX_ROWS:
                    raise ImportFileError(f'Son más de {MAX_ROWS} productos. Divide el archivo y súbelos por partes.')
    except (csv.Error, ValueError):
        raise ImportFileError('No se pudo leer el archivo.') from None
    if not rows:
        raise ImportFileError('El archivo no trae productos.')
    return rows


def _number(text):
    return text.replace('$', '').replace(',', '').replace('%', '').strip()


UNIT_ALIASES = {'kilo': 'kg', 'kilos': 'kg', 'kgs': 'kg', 'pz': 'pza', 'pzas': 'pza', 'lt': 'L', 'lts': 'L',
                'bulto': 'saco', 'metro cubico': 'm3'}


def _unit(text):
    folded = _fold(text)
    if not folded:
        return 'pza'
    for code, unit in UNITS.items():
        if folded in (code.lower(), _fold(unit.label), _fold(unit.label) + 's'):
            return code
    return UNIT_ALIASES.get(folded, folded)  # Si no existe, el formulario lo dirá.


def _existing(organization, row):
    products = Product.objects.for_org(organization)
    for field in ('barcode', 'sku'):
        if row.get(field):
            found = products.filter(**{field: row[field]}).first()
            if found:
                return found
    return None


def _form(organization, row):
    product = _existing(organization, row)
    data = {}
    if product:
        data = {field: getattr(product, field) for field in (
            'name', 'sku', 'barcode', 'description', 'base_unit', 'price', 'cost', 'tax_rate')}
        data.update(category=product.category_id, is_taxable=product.is_taxable)
    else:
        data = {'base_unit': _unit(row.get('base_unit')), 'tax_rate': '16', 'is_taxable': True}
    for field in ('name', 'sku', 'barcode'):
        if row.get(field):
            data[field] = row[field]
    for field in ('price', 'cost'):
        if row.get(field):
            data[field] = _number(row[field])
    if row.get('tax_rate'):
        data.update(tax_rate=_number(row['tax_rate']), is_taxable=True)
    if not product and row.get('stock'):
        data['initial_stock'] = _number(row['stock'])
    if row.get('category'):
        category = Category.objects.for_org(organization).filter(name__iexact=row['category']).first()
        data.pop('category', None)
        data['category' if category else 'new_category_name'] = category.pk if category else row['category']
    data = {key: value for key, value in data.items() if value is not None and value is not False}
    instance = product or Product(organization=organization)
    return ProductForm(data, instance=instance, organization=organization), product


def _errors(form):
    return ' '.join(
        f'{form.fields[name].label}: {" ".join(errors)}' if name in form.fields else ' '.join(errors)
        for name, errors in form.errors.items())


def process(organization, branch, user, rows, *, save):
    """Revisa (y con `save`, guarda) las filas. Devuelve el resultado de cada una."""
    results, seen = [], {}
    for row in rows:
        result = {'row': row['row'], 'name': row.get('name', ''), 'error': '', 'action': ''}
        results.append(result)
        keys = [(field, row[field].lower()) for field in ('barcode', 'sku') if row.get(field)]
        repeated = next((seen[key] for key in keys if key in seen), None)
        if repeated:
            result['error'] = f'Repite el código o SKU de la fila {repeated}.'
            continue
        form, product = _form(organization, row)
        if not form.is_valid():
            result['error'] = _errors(form)
            continue
        seen.update({key: row['row'] for key in keys})
        result['action'] = 'update' if product else 'new'
        if not save:
            continue
        try:
            with transaction.atomic():
                saved = form.save(commit=False)
                new_name = form.cleaned_data.get('new_category_name', '').strip()
                if new_name:
                    saved.category = (
                        Category.objects.for_org(organization).filter(name__iexact=new_name).first()
                        or Category.objects.create(organization=organization, name=new_name))
                saved.save()
                stock = form.cleaned_data.get('initial_stock')
                if not product and stock and branch:
                    add_stock(saved, branch, stock, user=user, reference='Importación desde Excel')
        except (IntegrityError, ValueError):
            result.update(error='No se pudo guardar: revisa que el código y el SKU no estén en uso.', action='')
    return results


def template_file():
    from openpyxl import Workbook
    from openpyxl.styles import Font
    book = Workbook()
    sheet = book.active
    sheet.title = 'Productos'
    sheet.append([title for _, title, _ in COLUMNS])
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for index, letter in enumerate('ABCDEFGHI'):
        sheet.column_dimensions[letter].width = 32 if index == 0 else 18
    # Como texto, Excel no convierte los códigos largos ni borra sus ceros.
    for row in range(2, MAX_ROWS + 2):
        for letter in 'DE':
            sheet[f'{letter}{row}'].number_format = '@'
    output = io.BytesIO()
    book.save(output)
    return output.getvalue()
