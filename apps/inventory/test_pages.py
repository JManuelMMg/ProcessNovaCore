"""Pantallas de inventario: lo que se ve, con qué palabras y quién lo ve."""
import re
from decimal import Decimal as D

from django.urls import reverse

from apps.users.models import Branch

from .models import Category, Stock, StockMovement
from .services import add_stock
from .test_stock_entry import StockEntryTestCase

LISTS = ('product_list', 'stock_list', 'movement_list', 'category_list')


class PageCase(StockEntryTestCase):
    def html(self, name, *args):
        response = self.client.get(reverse(f'inventory:{name}', args=args))
        self.assertEqual(response.status_code, 200)
        return re.sub(r'\s+', ' ', response.content.decode())

    def main(self, name, *args):
        """Solo el contenido: el riel también tiene enlaces con aria-current."""
        html = self.html(name, *args)
        return html[html.index('<main'):html.index('</main>')]


class LabelTests(PageCase):
    def test_product_form_errors_name_the_field_in_spanish(self):
        response = self.client.post(reverse('inventory:product_create'), {
            'name': 'Otro', 'sku': 'X-1', 'barcode': 'CEM-1', 'base_unit': 'pza', 'price': '1',
            'tax_rate': '16', 'presentations-TOTAL_FORMS': '0', 'presentations-INITIAL_FORMS': '0',
        })
        html = response.content.decode()
        self.assertIn('Código de barras: Este código', html)
        self.assertNotIn('Barcode', html)

    def test_category_form_labels_are_in_spanish(self):
        html = self.main('category_create')
        for label in ('Nombre', 'Descripción', 'Categoría padre'):
            self.assertRegex(html, rf'<label[^>]*>\s*{label}')
        for english in ('>Name', '>Description', '>Parent'):
            self.assertNotIn(english, html)


class ListTests(PageCase):
    def setUp(self):
        super().setUp()
        add_stock(self.cement, self.branch, '0.5', user=self.admin)

    def test_each_list_marks_its_tab(self):
        for name in LISTS:
            url = reverse(f'inventory:{name}')
            current = re.findall(r'<a href="([^"]+)"[^>]*aria-current="page"', self.main(name))
            self.assertEqual(current, [url], name)

    def test_low_stock_row_says_so_in_words(self):
        Stock.objects.filter(product=self.cement).update(min_quantity=D('1'))
        rows = re.findall(r'<tr[^>]*>.*?</tr>', self.main('stock_list'))
        cement = next(row for row in rows if 'Cemento' in row)
        self.assertIn('Bajo', cement)
        product = next(row for row in rows if 'Producto' in row and '<td' in row)
        self.assertNotIn('Bajo', product)

    def test_inactive_product_is_marked(self):
        self.soda.is_active = False
        self.soda.save()
        rows = re.findall(r'<tr[^>]*>.*?</tr>', self.main('product_list'))
        soda = next(row for row in rows if 'Refresco' in row)
        cement = next(row for row in rows if 'Cemento' in row)
        self.assertIn('Inactivo', soda)
        self.assertNotIn('Inactivo', cement)

    def test_cells_carry_their_heading_for_narrow_screens(self):
        for name in ('product_list', 'stock_list', 'movement_list'):
            html = self.main(name)
            self.assertIn('class="tabla"', html, name)
            self.assertRegex(html, r'<td[^>]*data-th="', name)


class DetailTests(PageCase):
    def setUp(self):
        super().setUp()
        add_stock(self.cement, self.branch, '2', user=self.admin)

    def test_detail_never_shows_none_and_names_the_branch(self):
        html = self.main('product_detail', self.cement.pk)
        self.assertNotIn('None', html)
        rows = re.findall(r'<tr[^>]*>.*?</tr>', html)
        movement = next(row for row in rows if 'Entrada' in row)
        self.assertIn('Matriz', movement)

    def test_detail_movements_of_other_branches_are_hidden_from_branch_staff(self):
        north = Branch.objects.create(organization=self.org, name='Sucursal Norte')
        add_stock(self.cement, north, '7', user=self.admin)
        self.assertIn('Sucursal Norte', self.main('product_detail', self.cement.pk))
        self.client.force_login(self.make_user('cajero', 'employee'))
        html = self.main('product_detail', self.cement.pk)
        self.assertNotIn('Sucursal Norte', html)
        self.assertNotIn('7 kg', html)
        self.assertEqual(StockMovement.objects.filter(product=self.cement).count(), 2)

    def test_detail_lists_presentations_with_their_price(self):
        self.make_presentation(
            self.cement, name='Saco 25 kg', factor=D('25'), price=D('180'), is_active=False,
        )
        rows = re.findall(r'<tr[^>]*>.*?</tr>', self.main('product_detail', self.cement.pk))
        sack = next(row for row in rows if 'Bulto 50 kg' in row)
        for text in ('50 kg', 'BULTO-50', '$400.00', 'Calculado'):
            self.assertIn(text, sack)
        small = next(row for row in rows if 'Saco 25 kg' in row)
        for text in ('$180.00', 'Precio propio', 'Inactiva'):
            self.assertIn(text, small)

    def test_category_list_is_reachable_from_the_tabs(self):
        Category.objects.create(organization=self.org, name='Agregados')
        self.assertIn(reverse('inventory:category_list'), self.main('product_list'))
        self.assertIn('Agregados', self.main('category_list'))
