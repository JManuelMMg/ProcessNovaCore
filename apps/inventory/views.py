from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.views.decorators.http import require_POST, require_GET
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from datetime import timedelta
from django.db import IntegrityError, transaction
from django.db.models import Prefetch, Sum, Q
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from functools import wraps
import json
import unicodedata

from apps.sales.cart import resolve_code, unit_price_for
from apps.sales.pricing import CENT, MAX_MONEY
from core.permissions import permission_required, tenant_required
from .models import Product, ProductPresentation, Stock, StockMovement, Category
from .forms import ProductForm, CategoryForm, PresentationFormSet
from .profiles import merge
from .services import add_stock, barcode_in_use, read_quantity
from .units import UNITS, QuantityError, capture_units_for, format_quantity

MAX_ID = 2 ** 63 - 1


def _products_qs(request):
    return Product.objects.for_org(request.organization)


def _stocks_qs(request):
    qs = Stock.objects.for_org(request.organization).select_related('product', 'branch')
    if request.user_role != 'admin_central' and request.branch:
        qs = qs.filter(branch=request.branch)
    return qs


@login_required
@tenant_required
@permission_required('inventory_view')
def product_list(request):
    products = _products_qs(request).select_related('category')
    query = request.GET.get('q', '').strip()
    if query:
        products = products.filter(Q(name__icontains=query) | Q(sku__icontains=query) | Q(barcode__icontains=query))
    return render(request, 'inventory/product_list.html', {'products': products, 'query': query})


@login_required
@tenant_required
@permission_required('inventory_view')
def product_detail(request, pk):
    product = get_object_or_404(_products_qs(request), pk=pk)
    stocks = product.stocks.select_related('branch', 'location')
    movements = product.movements.select_related('stock__branch', 'stock__location', 'created_by')
    if request.user_role != 'admin_central' and request.branch:
        stocks = stocks.filter(branch=request.branch)
        movements = movements.filter(stock__branch=request.branch)
    presentations = ProductPresentation.objects.for_org(request.organization).filter(
        product=product,
    )
    return render(request, 'inventory/product_detail.html', {
        'product': product,
        'stocks': stocks,
        'movements': movements[:50],
        'presentations': [
            (item, unit_price_for(product, item, 'retail')) for item in presentations
        ],
    })


def _resolve_category(form, organization):
    new_name = form.cleaned_data.get('new_category_name', '').strip()
    if new_name:
        category, _ = Category.objects.get_or_create(
            organization=organization,
            name=new_name,
            defaults={'description': ''},
        )
        return category
    return form.cleaned_data.get('category')


@login_required
@tenant_required
@permission_required('inventory_create')
def category_list(request):
    categories = Category.objects.for_org(request.organization).select_related('parent')
    return render(request, 'inventory/category_list.html', {'categories': categories})


@login_required
@tenant_required
@permission_required('inventory_create')
def category_create(request):
    if request.method == 'POST':
        form = CategoryForm(request.POST, organization=request.organization)
        if form.is_valid():
            category = form.save(commit=False)
            category.organization = request.organization
            category.save()
            messages.success(request, f'Categoría "{category.name}" creada.')
            next_url = request.GET.get('next') or request.POST.get('next')
            if next_url and url_has_allowed_host_and_scheme(
                next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure(),
            ):
                return redirect(next_url)
            return redirect('inventory:category_list')
    else:
        form = CategoryForm(organization=request.organization)
    return render(request, 'inventory/category_form.html', {'form': form})


@login_required
@tenant_required
@permission_required('inventory_create')
@require_POST
def api_create_category(request):
    data = json.loads(request.body)
    name = data.get('name', '').strip()
    if not name:
        return JsonResponse({'error': 'El nombre es requerido'}, status=400)
    category, created = Category.objects.get_or_create(
        organization=request.organization,
        name=name,
        defaults={'description': data.get('description', '')},
    )
    return JsonResponse({
        'id': category.id,
        'name': category.name,
        'created': created,
    })


def _save_product(request, form, presentations):
    """Guarda producto, presentaciones y stock inicial: todo o nada."""
    creating = form.instance.pk is None
    with transaction.atomic():
        product = form.save(commit=False)
        product.category = _resolve_category(form, request.organization)
        product.save()
        presentations.save()
        initial_stock = form.cleaned_data.get('initial_stock')
        if creating and initial_stock and request.branch:
            add_stock(
                product, request.branch, initial_stock,
                user=request.user, reference='Alta de producto',
            )
    return product


def _product_page(request, product=None):
    """Alta (sin `product`) o edición de un producto con sus presentaciones."""
    editing = product is not None
    instance = product if editing else Product(organization=request.organization)
    data = request.POST if request.method == 'POST' else None
    form = ProductForm(data, instance=instance, organization=request.organization)
    presentations = PresentationFormSet(data, instance=instance)
    if data is not None:
        # El formulario va primero: el formset usa la unidad y el código que deja en instance.
        form_ok = form.is_valid()
        if presentations.is_valid() and form_ok:
            try:
                saved = _save_product(request, form, presentations)
            except IntegrityError:
                # Otra petición guardó el mismo SKU o código entre la revisión y el guardado.
                form.add_error(
                    None, 'No se pudo guardar: el SKU o el código de barras ya está en uso.',
                )
            else:
                done = 'actualizado' if editing else 'creado correctamente'
                messages.success(request, f'Producto "{saved.name}" {done}.')
                return redirect('inventory:product_detail', pk=saved.pk)
    context = {
        'form': form,
        'presentations': presentations,
        'categories': Category.objects.for_org(request.organization),
        'presentation_names': merge(request.organization.business_types).presentations,
    }
    if editing:
        context.update(product=product, editing=True)
    return render(request, 'inventory/product_form.html', context)


@login_required
@tenant_required
@permission_required('inventory_create')
def product_create(request):
    return _product_page(request)


@login_required
@tenant_required
@permission_required('inventory_edit')
def product_edit(request, pk):
    """Editar un producto existente."""
    return _product_page(request, get_object_or_404(_products_qs(request), pk=pk))


@login_required
@tenant_required
@permission_required('inventory_view')
def stock_list(request):
    stocks = _stocks_qs(request)
    return render(request, 'inventory/stock_list.html', {'stocks': stocks})


@login_required
@tenant_required
@permission_required('inventory_create')
def stock_intake(request):
    presentations = ProductPresentation.objects.for_org(request.organization).filter(
        is_active=True,
    )
    products = list(
        _products_qs(request).filter(is_active=True).order_by('name')
        .prefetch_related(Prefetch('presentations', queryset=presentations))
    )
    return render(request, 'inventory/stock_intake.html', {
        'products': products,
        'products_data': [_intake_data(product) for product in products],
    })


def _intake_data(product):
    """Lo que la pantalla de entradas necesita saber de un producto."""
    return {
        'id': product.id,
        'name': product.name,
        'sku': product.sku or '',
        'barcode': product.barcode or '',
        'unit': product.base_unit,
        'decimals': product.unit.decimals,
        'capture_units': capture_units_for(product.base_unit),
        'presentations': [{
            'id': presentation.id,
            'name': presentation.name,
            'factor': format_quantity(presentation.factor),
            'barcode': presentation.barcode,
        } for presentation in product.presentations.all()],
    }


@login_required
@tenant_required
@permission_required('inventory_view')
def movement_list(request):
    movements = StockMovement.objects.for_org(request.organization).select_related(
        'product', 'stock__branch', 'stock__location', 'created_by'
    )
    if request.user_role != 'admin_central' and request.branch:
        movements = movements.filter(stock__branch=request.branch)
    return render(request, 'inventory/movement_list.html', {'movements': movements[:100]})


class EntryError(Exception):
    """Entrada de inventario que no se puede atender; el mensaje se muestra al usuario."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _entry_errors(view_func):
    """Responde los errores como JSON. Lo escrito en la transacción ya se habrá deshecho."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        try:
            return view_func(request, *args, **kwargs)
        except EntryError as error:
            return JsonResponse({'error': str(error)}, status=error.status)
        except QuantityError as error:
            return JsonResponse({'error': str(error)}, status=400)
    return wrapper


def _read_json(request):
    try:
        data = json.loads(request.body)
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict):
        raise EntryError('La petición no es válida.')
    return data


def _read_text(data, key, name, max_length=255):
    """Texto sin espacios alrededor ('' si falta) y que la base de datos pueda guardar."""
    value = data.get(key)
    if value is None:
        return ''
    if isinstance(value, str):
        value = value.strip()
        # Cc: caracteres de control (incluye el nulo). Cs: mitades sueltas de UTF-16.
        if len(value) <= max_length and not any(
            unicodedata.category(char) in ('Cc', 'Cs') for char in value
        ):
            return value
    raise EntryError(f'{name}: valor no válido.')


def _read_code(data, key, name, max_length=255):
    """Código de barras o SKU: la caja descarta los que tienen caracteres no imprimibles."""
    code = _read_text(data, key, name, max_length)
    if not code.isprintable():
        raise EntryError(f'{name}: valor no válido.')
    return code


def _read_money(value, name):
    """Importe no negativo, redondeado a centavos."""
    if isinstance(value, (int, float, str)) and not isinstance(value, bool):
        try:
            amount = Decimal(str(value).strip().replace(',', '.'))
        except InvalidOperation:
            pass
        else:
            # Se compara antes de redondear: un número enorme desbordaría el contexto.
            if amount.is_finite() and 0 <= amount <= MAX_MONEY:
                return abs(amount.quantize(CENT, rounding=ROUND_HALF_UP))  # Evita el -0.00.
    raise EntryError(f'{name}: escribe un importe válido, de cero en adelante.')


def _read_id(value, name):
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) < 20:
        value = int(value)
    if isinstance(value, int) and not isinstance(value, bool) and 0 < value <= MAX_ID:
        return value
    raise EntryError(f'{name}: identificador no válido.')


def _is_zero(raw) -> bool:
    if not isinstance(raw, (int, float, str)) or isinstance(raw, bool):
        return False
    try:
        return Decimal(str(raw).strip().replace(',', '.')).is_zero()
    except InvalidOperation:
        return False


def _find_presentation(request, product, presentation_id):
    """Presentación activa del producto; None si no se pide ninguna."""
    if presentation_id is None or presentation_id == '':
        return None
    presentation = ProductPresentation.objects.for_org(request.organization).filter(
        pk=_read_id(presentation_id, 'Presentación'), product=product, is_active=True,
    ).first()
    if not presentation:
        raise EntryError('Presentación no encontrada para este producto.', status=404)
    return presentation


@login_required
@tenant_required
@permission_required('inventory_create')
@require_POST
@_entry_errors
def api_quick_create(request):
    """Alta de un producto escaneado, con su primera entrada: todo o nada."""
    data = _read_json(request)
    barcode = _read_code(data, 'barcode', 'Código de barras')
    name = _read_text(data, 'name', 'Nombre')
    sku = _read_code(data, 'sku', 'SKU', max_length=100)
    if not barcode or not name:
        raise EntryError('Código de barras y nombre son requeridos')

    base_unit = data.get('base_unit')
    if base_unit is None or base_unit == '':
        base_unit = 'pza'
    if not isinstance(base_unit, str) or base_unit not in UNITS:
        raise EntryError('Unidad base no válida.')
    cost = data.get('cost')
    product = Product(
        organization=request.organization,
        name=name,
        # Un código más largo que el SKU deja que se genere uno.
        sku=sku or (barcode if len(barcode) <= 100 else ''),
        barcode=barcode,
        base_unit=base_unit,
        price=_read_money(data.get('price', 0), 'Precio'),
        cost=None if cost is None or cost == '' else _read_money(cost, 'Costo'),
    )
    # Un producto nuevo aún no tiene presentaciones: la que se pida es de otro.
    if data.get('presentation_id') not in (None, ''):
        raise EntryError('Presentación no encontrada para este producto.', status=404)
    quantity = data.get('quantity', 1)
    capture_unit = data.get('capture_unit')
    has_stock = not _is_zero(quantity)
    if has_stock:
        # Se valida antes de crear nada, haya o no sucursal donde guardarlo.
        read_quantity(product, None, quantity, capture_unit)

    if barcode_in_use(request.organization, barcode):
        raise EntryError('Este código de barras ya lo usa otro producto o presentación.')
    if product.sku and _products_qs(request).filter(sku=product.sku).exists():
        raise EntryError('Ya existe un producto con este SKU.')
    try:
        with transaction.atomic():
            product.save()
            if has_stock and request.branch:
                add_stock(
                    product, request.branch, quantity, capture_unit=capture_unit,
                    user=request.user, reference='Alta rápida por escaneo',
                )
    except IntegrityError:
        # Otra petición guardó el mismo SKU o código entre la revisión y el guardado.
        raise EntryError(
            'No se pudo guardar: el SKU o el código de barras ya está en uso.',
        ) from None

    return JsonResponse({
        'product': {
            'id': product.id,
            'name': product.name,
            'price': float(product.price),
            'sku': product.sku,
            'barcode': product.barcode,
            'base_unit': product.base_unit,
        },
        'created': True,
    })


@login_required
@tenant_required
@permission_required('inventory_create')
@require_POST
@_entry_errors
def api_add_stock(request):
    """Entrada por producto o código escaneado, en unidad base, g/ml o presentación."""
    data = _read_json(request)
    barcode = _read_code(data, 'barcode', 'Código de barras')
    product_id = data.get('product_id')

    product = presentation = None
    if product_id not in (None, ''):
        product = _products_qs(request).filter(pk=_read_id(product_id, 'Producto')).first()
    elif barcode:
        # Como la caja: primero presentaciones y productos activos.
        match = resolve_code(request.organization, barcode)
        if match:
            product, presentation = match
        else:
            # Un producto inactivo también se puede reabastecer.
            product = _products_qs(request).filter(
                Q(barcode__iexact=barcode) | Q(sku__iexact=barcode)
            ).first()
    if not product:
        raise EntryError('Producto no encontrado', status=404)
    if not request.branch:
        raise EntryError('No hay sucursal activa')
    # Si la petición la indica, manda sobre la del código ('' es la unidad base).
    if 'presentation_id' in data:
        presentation = _find_presentation(request, product, data['presentation_id'])

    stock = add_stock(
        product, request.branch, data.get('quantity', 1), presentation=presentation,
        capture_unit=data.get('capture_unit'), user=request.user, reference='Entrada por escaneo',
    )
    return JsonResponse({
        'success': True,
        'product_name': product.name,
        'new_quantity': float(stock.quantity),
        'unit': product.base_unit,
    })


@login_required
@tenant_required
@permission_required('inventory_view')
def low_stock_alerts(request):
    """View to show low stock alerts."""
    stocks = _stocks_qs(request)
    low_stock = []
    for stock in stocks:
        if stock.quantity <= stock.min_quantity:
            low_stock.append(stock)
    return render(request, 'inventory/low_stock.html', {'low_stock': low_stock})


@login_required
@tenant_required
@permission_required('inventory_view')
@require_GET
def api_low_stock(request):
    """API endpoint to get low stock products."""
    stocks = _stocks_qs(request)
    low_stock_data = []
    for stock in stocks:
        if stock.quantity <= stock.min_quantity:
            low_stock_data.append({
                'product_id': stock.product.id,
                'product_name': stock.product.name,
                'product_sku': stock.product.sku,
                'stock_quantity': float(stock.quantity),
                'min_quantity': float(stock.min_quantity),
                'branch_name': stock.branch.name if stock.branch else 'General',
                'needs_restock': True
            })
    return JsonResponse({
        'low_stock': low_stock_data,
        'count': len(low_stock_data)
    })
