"""Importar productos desde Excel y CSV."""
import io
import re
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from openpyxl import Workbook, load_workbook

from apps.users.testing import TenantTestCase

from .models import Product, Stock


class ImportTests(TenantTestCase):
    def upload(self, rows, name='lista.xlsx'):
        if name.endswith('.xlsx'):
            book = Workbook()
            for row in rows:
                book.active.append(row)
            data = io.BytesIO()
            book.save(data)
            content = data.getvalue()
        else:
            content = '\n'.join(';'.join(map(str, row)) for row in rows).encode('latin-1')
        return self.client.post(reverse('inventory:product_import'),
                                {'file': SimpleUploadedFile(name, content)})

    def confirm(self, response):
        payload = re.search(r'name="payload" value="([^"]+)"', response.content.decode()).group(1)
        return self.client.post(reverse('inventory:product_import'), {'payload': payload})

    def test_preview_saves_nothing_and_confirm_creates_with_stock(self):
        preview = self.upload([
            ['Nombre', 'Precio', 'Código de barras', 'Existencia', 'Categoría', 'Unidad'],
            ['Frijol', 32.5, 7501000000012.0, 12.5, 'Abarrotes', 'Kilo'],
        ])
        self.assertContains(preview, '1 nuevo')
        self.assertFalse(Product.objects.filter(name='Frijol').exists())
        self.confirm(preview)
        product = Product.objects.get(name='Frijol')
        self.assertEqual((product.price, product.barcode, product.base_unit, product.category.name),
                         (Decimal('32.50'), '7501000000012', 'kg', 'Abarrotes'))
        self.assertEqual(Stock.objects.get(product=product).quantity, Decimal('12.5'))

    def test_existing_product_changes_price_but_not_stock(self):
        Product.objects.filter(pk=self.product.pk).update(barcode='123')
        self.confirm(self.upload([['nombre', 'precio', 'codigo', 'existencia'],
                                  ['Producto', '$1,150.00', '123', '999']]))
        self.product.refresh_from_db()
        self.assertEqual(self.product.price, Decimal('1150'))
        self.assertEqual(self.stock_quantity(), Decimal('10'))
        self.assertEqual(Product.objects.count(), 1)

    def test_bad_rows_are_explained_and_left_out(self):
        preview = self.upload([['Nombre', 'Precio', 'SKU'], ['Azúcar', 'gratis', ''], ['', 10, ''],
                               ['Sal', 10, 'S1'], ['Sal dos', 11, 'S1']], name='lista.csv')
        self.assertContains(preview, '3 con error')
        self.assertContains(preview, 'Repite el código')
        self.confirm(preview)
        self.assertEqual(sorted(Product.objects.values_list('name', flat=True)), ['Producto', 'Sal'])

    def test_wrong_files_and_tampered_payload(self):
        self.assertContains(self.upload([['Nombre']]), 'al menos las columnas')
        bad = self.client.post(reverse('inventory:product_import'),
                               {'file': SimpleUploadedFile('a.xlsx', b'no soy excel')})
        self.assertContains(bad, 'No se pudo leer')
        self.client.post(reverse('inventory:product_import'), {'payload': 'x'})
        self.assertEqual(Product.objects.count(), 1)

    def test_template_downloads_and_cashier_cannot_import(self):
        response = self.client.get(reverse('inventory:product_import_template'))
        self.assertEqual(load_workbook(io.BytesIO(response.content)).active['A1'].value, 'Nombre')
        self.client.force_login(self.make_user('caja', 'employee'))
        self.assertEqual(self.upload([['Nombre', 'Precio'], ['X', 1]]).status_code, 302)
