"""Entradas de stock, cantidades en pantalla y reportes con unidades."""
import json
import re
from datetime import datetime
from datetime import timezone as dt_timezone
from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.db.models import QuerySet
from django.template import Context, Template
from django.test import SimpleTestCase
from django.urls import reverse
from django.utils import timezone

from apps.ai_engine import services as ai
from apps.finance.cfdi import create_invoice_from_sale
from apps.inventory.models import Product, ProductPresentation, Stock, StockMovement
from apps.inventory.services import add_stock
from apps.inventory.units import MAX_QUANTITY, QuantityError
from apps.logistics.models import Order, OrderItem
from apps.sales.models import Sale, SaleItem
from apps.users.models import Branch, Organization
from apps.users.testing import TenantTestCase

D = Decimal


class StockEntryTestCase(TenantTestCase):
    """Cemento por kilo (bulto de 50 kg) y refresco por pieza (caja de 24), sin existencias."""

    def setUp(self):
        super().setUp()
        self.cement = self.make_product('Cemento', base_unit='kg', barcode='CEM-1', price=D('8'))
        self.sack = self.make_presentation(
            self.cement, name='Bulto 50 kg', factor=D('50'), barcode='BULTO-50',
        )
        self.soda = self.make_product('Refresco', barcode='SODA-1', price=D('10'))
        self.box = self.make_presentation(
            self.soda, name='Caja 24', factor=D('24'), barcode='BOX-24',
        )

    def make_product(self, name, organization=None, **fields):
        fields.setdefault('price', D('10'))
        return Product.objects.create(
            organization=organization or self.org, name=name, **fields,
        )

    def make_presentation(self, product, **fields):
        return ProductPresentation.objects.create(
            organization=product.organization, product=product, **fields,
        )

    def other_org(self):
        return Organization.objects.create(
            name='Otra', rfc='XEXX010101000', razon_social='Otra SA',
            regimen_fiscal='601', codigo_postal='01000',
        )

    def post(self, name, payload):
        body = payload if isinstance(payload, (str, bytes)) else json.dumps(payload)
        return self.client.post(
            reverse(f'inventory:{name}'), data=body, content_type='application/json',
        )

    def stock_of(self, product):
        stock = Stock.objects.filter(product=product, branch=self.branch).first()
        return stock.quantity if stock else D('0')


class AddStockApiTests(StockEntryTestCase):
    def add(self, product=None, **fields):
        if product is not None:
            fields['product_id'] = product.id
        return self.post('api_add_stock', fields)

    def add_ok(self, product=None, **fields):
        response = self.add(product, **fields)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def assertRejected(self, response, status=400):
        self.assertEqual(response.status_code, status, response.content)
        self.assertTrue(response.json()['error'])
        self.assertFalse(StockMovement.objects.exists())

    def test_three_sacks_of_50kg_add_150(self):
        data = self.add_ok(self.cement, presentation_id=self.sack.id, quantity=3)
        self.assertEqual(str(self.stock_of(self.cement)), '150.000')
        self.assertEqual((data['new_quantity'], data['unit']), (150, 'kg'))
        movement = StockMovement.objects.get()
        self.assertEqual(
            (movement.type, movement.quantity, movement.quantity_before,
             movement.quantity_after, movement.created_by, movement.organization),
            ('in', D('150'), D('0'), D('150'), self.admin, self.org),
        )

    def test_grams_are_stored_as_kilos(self):
        self.add_ok(self.cement, quantity=250, capture_unit='g')
        self.assertEqual(str(self.stock_of(self.cement)), '0.250')
        self.assertEqual(StockMovement.objects.get().quantity, D('0.250'))

    def test_entries_accumulate_in_one_stock_row(self):
        self.add_ok(self.cement, quantity='1,5', capture_unit='', presentation_id='')
        self.add_ok(self.cement, quantity='0.139', capture_unit=None, presentation_id=None)
        stock = Stock.objects.get(product=self.cement)
        self.assertEqual(stock.quantity, D('1.639'))
        self.assertEqual(stock.available_quantity, D('1.639'))

    def test_scanned_presentation_barcode_adds_the_presentation(self):
        self.add_ok(barcode=' bulto-50 ', quantity=2)
        self.assertEqual(self.stock_of(self.cement), D('100'))

    def test_explicit_base_unit_wins_over_scanned_presentation(self):
        self.add_ok(barcode='BULTO-50', quantity=2, presentation_id='')
        self.assertEqual(self.stock_of(self.cement), D('2'))

    def test_inactive_product_can_still_be_restocked_by_code(self):
        self.soda.is_active = False
        self.soda.save()
        self.add_ok(barcode='soda-1', quantity=4)
        self.assertEqual(self.stock_of(self.soda), D('4'))

    def test_fractional_pieces_are_rejected(self):
        response = self.add(self.soda, quantity='0.5')
        self.assertRejected(response)
        self.assertIn('enteras', response.json()['error'])

    def test_fractional_presentations_are_rejected(self):
        self.assertRejected(self.add(self.cement, presentation_id=self.sack.id, quantity='1.5'))

    def test_presentation_does_not_admit_capture_unit(self):
        self.assertRejected(self.add(
            self.cement, presentation_id=self.sack.id, quantity=1, capture_unit='g',
        ))

    def test_presentation_of_other_product_is_not_found(self):
        self.assertRejected(self.add(self.cement, presentation_id=self.box.id, quantity=1), 404)

    def test_presentation_of_other_organization_is_not_found(self):
        foreign = self.make_product('Ajeno', organization=self.other_org())
        presentation = self.make_presentation(foreign, name='Caja', factor=D('2'))
        self.assertRejected(self.add(self.soda, presentation_id=presentation.id, quantity=1), 404)

    def test_inactive_presentation_is_not_found(self):
        self.box.is_active = False
        self.box.save()
        self.assertRejected(self.add(self.soda, presentation_id=self.box.id, quantity=1), 404)

    def test_product_of_other_organization_is_not_found(self):
        foreign = self.make_product('Ajeno', organization=self.other_org(), barcode='AJENO-1')
        self.assertRejected(self.add(foreign, quantity=1), 404)
        self.assertRejected(self.add(barcode='AJENO-1', quantity=1), 404)

    def test_invalid_quantities_are_rejected(self):
        values = ('', 'abc', 0, -1, 'NaN', 'Infinity', '1e30', 1e30, None, True, [], {},
                  '0.0001', '1e-999999999', str(MAX_QUANTITY + 1))
        for value in values:
            with self.subTest(value=value):
                self.assertRejected(self.add(self.cement, quantity=value))

    def test_presentation_total_cannot_overflow(self):
        self.assertRejected(self.add(
            self.cement, presentation_id=self.sack.id, quantity='999999999',
        ))

    def test_resulting_stock_cannot_overflow(self):
        Stock.objects.create(
            organization=self.org, product=self.cement, branch=self.branch,
            quantity=MAX_QUANTITY,
        )
        self.assertRejected(self.add(self.cement, quantity=1))
        self.assertEqual(self.stock_of(self.cement), MAX_QUANTITY)

    def test_malformed_requests_are_rejected(self):
        huge_number = '{"product_id": %d, "quantity": %s}' % (self.soda.id, '9' * 5000)
        bodies = (
            '', 'x', '[]', '"texto"', '[' * 100000, b'\xff\xfe\x00', huge_number,
            {'product_id': 'abc'}, {'product_id': 10 ** 30}, {'product_id': -1},
            {'product_id': 1.5}, {'product_id': True}, {'product_id': [1]},
            {'barcode': 5}, {'barcode': ['x']}, {'barcode': 'SODA\x001'},
            {'barcode': '\ud800'},
            {'product_id': self.soda.id, 'presentation_id': 'abc'},
            {'product_id': self.soda.id, 'presentation_id': 10 ** 30},
            {'product_id': self.soda.id, 'capture_unit': 'lb'},
            {'product_id': self.soda.id, 'capture_unit': ['g']},
        )
        for body in bodies:
            with self.subTest(body=str(body)[:60]):
                self.assertRejected(self.add(**body) if isinstance(body, dict)
                                    else self.post('api_add_stock', body))

    def test_missing_product_is_not_found(self):
        for fields in ({}, {'barcode': ''}, {'barcode': 'NADA'}, {'barcode': 'x' * 255}):
            with self.subTest(fields=fields):
                self.assertRejected(self.add(**fields), 404)


class AddStockServiceTests(StockEntryTestCase):
    def test_add_stock_returns_stock_in_base_unit(self):
        stock = add_stock(
            self.cement, self.branch, 3, presentation=self.sack, user=self.admin,
            reference='Compra',
        )
        stock.refresh_from_db()
        self.assertEqual((stock.quantity, stock.branch), (D('150'), self.branch))
        self.assertEqual(StockMovement.objects.get().reference, 'Compra')

    def test_each_branch_keeps_its_own_stock(self):
        other = Branch.objects.create(organization=self.org, name='Norte')
        add_stock(self.cement, self.branch, 1)
        add_stock(self.cement, other, 2)
        self.assertEqual(self.stock_of(self.cement), D('1'))
        self.assertEqual(Stock.objects.get(product=self.cement, branch=other).quantity, D('2'))

    def test_presentation_of_other_product_is_rejected(self):
        with self.assertRaises(QuantityError):
            add_stock(self.cement, self.branch, 1, presentation=self.box)
        self.assertFalse(Stock.objects.filter(product=self.cement).exists())

    def test_reads_current_quantity_not_a_cached_one(self):
        add_stock(self.cement, self.branch, 10)
        cached = Product.objects.prefetch_related('stocks').get(pk=self.cement.pk)
        list(cached.stocks.all())
        Stock.objects.filter(product=self.cement).update(quantity=D('4'))
        add_stock(cached, self.branch, 1)
        self.assertEqual(self.stock_of(self.cement), D('5'))

    def locked_models(self, action):
        original = QuerySet.select_for_update
        locked = []

        def spy(queryset, *args, **kwargs):
            locked.append(queryset.model)
            return original(queryset, *args, **kwargs)

        with mock.patch.object(QuerySet, 'select_for_update', spy):
            response = action()
        self.assertIn(response.status_code, (200, 302), response.content)
        return locked

    def test_every_stock_entry_view_locks_the_stock(self):
        actions = {
            'add_stock': lambda: self.post(
                'api_add_stock', {'product_id': self.product.id, 'quantity': 1},
            ),
            'quick_create': lambda: self.post(
                'api_quick_create', {'barcode': 'Q-1', 'name': 'Rapido', 'price': 1},
            ),
            'product_create': lambda: self.client.post(reverse('inventory:product_create'), {
                'name': 'Alta', 'base_unit': 'pza', 'price': '1', 'tax_rate': '16',
                'initial_stock': '2',
                'presentations-TOTAL_FORMS': '0', 'presentations-INITIAL_FORMS': '0',
            }),
        }
        for name, action in actions.items():
            with self.subTest(view=name):
                self.assertIn(Stock, self.locked_models(action))
        self.assertEqual(StockMovement.objects.count(), 3)


class QuickCreateTests(StockEntryTestCase):
    def create(self, **fields):
        fields = {'barcode': 'NEW-1', 'name': 'Clavo', 'price': '25.50', **fields}
        return self.post('api_quick_create', fields)

    def create_ok(self, **fields):
        response = self.create(**fields)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(response.json()['created'])
        return Product.objects.get(pk=response.json()['product']['id'])

    def assertNothingCreated(self, response, status=400):
        self.assertEqual(response.status_code, status, response.content)
        self.assertTrue(response.json()['error'])
        self.assertEqual(Product.objects.count(), 3)
        self.assertEqual(Stock.objects.count(), 1)
        self.assertFalse(StockMovement.objects.exists())

    def test_quick_create_with_base_unit(self):
        product = self.create_ok(base_unit='kg', quantity='2,5', cost='10.005', sku='CL-1')
        self.assertEqual(
            (product.base_unit, product.price, product.cost, product.sku, product.organization),
            ('kg', D('25.50'), D('10.01'), 'CL-1', self.org),
        )
        self.assertEqual(self.stock_of(product), D('2.500'))
        movement = StockMovement.objects.get()
        self.assertEqual(
            (movement.quantity, movement.reference, movement.created_by),
            (D('2.500'), 'Alta rápida por escaneo', self.admin),
        )

    def test_quick_create_with_capture_unit(self):
        product = self.create_ok(base_unit='kg', quantity=250, capture_unit='g')
        self.assertEqual(self.stock_of(product), D('0.250'))

    def test_quick_create_defaults(self):
        product = self.create_ok(cost=None, base_unit='', capture_unit='', presentation_id='')
        self.assertEqual((product.base_unit, product.cost, product.sku), ('pza', None, 'NEW-1'))
        self.assertEqual(self.stock_of(product), D('1'))

    def test_zero_quantity_creates_product_without_stock(self):
        for index, zero in enumerate((0, '0', '0.000')):
            with self.subTest(zero=zero):
                product = self.create_ok(barcode=f'Z-{index}', quantity=zero)
                self.assertFalse(product.stocks.exists())

    def test_long_barcode_gets_a_generated_sku(self):
        product = self.create_ok(barcode='9' * 200)
        self.assertTrue(product.sku.startswith('PN-'))

    def test_barcode_used_by_a_product_is_rejected(self):
        response = self.create(barcode=' soda-1 ')
        self.assertNothingCreated(response)
        self.assertIn('código de barras', response.json()['error'])

    def test_barcode_used_by_a_presentation_is_rejected(self):
        self.assertNothingCreated(self.create(barcode='box-24'))

    def test_barcode_of_other_organization_is_free(self):
        self.make_product('Ajeno', organization=self.other_org(), barcode='NEW-1')
        self.create_ok()

    def test_sku_in_use_is_rejected(self):
        response = self.create(sku=self.soda.sku)
        self.assertNothingCreated(response)
        self.assertIn('SKU', response.json()['error'])

    def test_presentation_of_other_product_is_not_found(self):
        self.assertNothingCreated(self.create(presentation_id=self.box.id), 404)

    def test_invalid_values_are_rejected(self):
        bad_money = (-1, '-0.01', 'NaN', 'Infinity', '-Infinity', '1e30', 1e30,
                     '1e999999999', '9999999999.995', 'abc', True, [], {})
        bad_quantity = (-1, 'NaN', 'Infinity', '1e30', '', 'abc', '0.5', None, [], True)
        cases = [{'price': value} for value in (*bad_money, '', None)]
        cases += [{'cost': value} for value in bad_money]
        cases += [{'quantity': value} for value in bad_quantity]
        cases += [
            {'base_unit': 'lb'}, {'base_unit': ['kg']}, {'base_unit': 5},
            {'capture_unit': 'g'}, {'base_unit': 'kg', 'capture_unit': ['g']},
            {'name': 5}, {'name': ''}, {'name': 'x' * 256}, {'name': 'a\x00b'},
            {'name': '\ud800'}, {'barcode': ''}, {'barcode': 7501}, {'barcode': 'x' * 256},
            {'barcode': 'a\x00b'}, {'sku': 'x' * 101}, {'sku': ['x']},
        ]
        for case in cases:
            with self.subTest(case=str(case)[:60]):
                self.assertNothingCreated(self.create(**case))

    def test_malformed_body_is_rejected(self):
        for body in ('', 'x', '[]', 'null', '[' * 100000):
            with self.subTest(body=body[:20]):
                self.assertNothingCreated(self.post('api_quick_create', body))

    def test_failed_stock_entry_leaves_no_product(self):
        with mock.patch(
            'apps.inventory.views.add_stock', side_effect=QuantityError('Sin stock.'),
        ):
            self.assertNothingCreated(self.create())


class QuantityFilterTests(SimpleTestCase):
    def render(self, expression, value):
        return Template('{% load quantities %}{{ ' + expression + ' }}').render(
            Context({'v': value}),
        )

    def test_qty_removes_extra_zeros(self):
        cases = {
            D('0.139000'): '0.139', D('2.000'): '2', D('100'): '100', D('0.000'): '0',
            D('1E+3'): '1000', 5: '5', '12.500': '12.5',
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(self.render('v|qty', value), expected)

    def test_qty_leaves_other_values_alone(self):
        self.assertEqual(self.render('v|qty', None), '')
        self.assertEqual(self.render('v|qty', ''), '')
        self.assertEqual(self.render('v|qty', '<b>'), '&lt;b&gt;')
        self.assertEqual(self.render('v|qty', D('NaN')), 'NaN')

    def test_unit_price_keeps_at_least_two_decimals(self):
        cases = {
            D('100.000000'): '100.00', D('0.862069'): '0.862069', D('12.500000'): '12.50',
            D('1.234500'): '1.2345', D('0'): '0.00',
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(self.render('v|unit_price', value), expected)
        self.assertEqual(self.render('v|unit_price', None), '')


class QuantityPagesTests(StockEntryTestCase):
    def setUp(self):
        super().setUp()
        add_stock(self.cement, self.branch, '0.139', user=self.admin)

    def page(self, name, *args):
        response = self.client.get(reverse(name, args=args))
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def assertShows(self, html, *texts):
        # Se compara sin los saltos de línea de la plantilla.
        flat = re.sub(r'\s+', ' ', html)
        for text in texts:
            self.assertIn(text, flat)

    def test_stock_list(self):
        html = self.page('inventory:stock_list')
        self.assertShows(html, '0.139 kg', '10 pza')
        self.assertNotIn('0.139000', html)
        self.assertNotIn('10.000', html)

    def test_movement_list(self):
        html = self.page('inventory:movement_list')
        self.assertShows(html, '0.139 kg')

    def test_product_detail(self):
        add_stock(self.cement, self.branch, '1.861', user=self.admin)
        html = self.page('inventory:product_detail', self.cement.pk)
        self.assertShows(html, '2 kg', '0.139 kg', '1.861 kg', '$8.00 / kg')
        self.assertNotIn('2.000', html)

    def test_product_list_shows_price_per_unit(self):
        self.assertShows(self.page('inventory:product_list'), '$8.00 / kg', '$10.00 / pza')

    def test_stock_intake_passes_products_as_data(self):
        self.cement.name = '</script><script>alert(1)</script>'
        self.cement.save()
        html = self.page('inventory:stock_intake')
        self.assertNotIn('<script>alert(1)', html)
        match = re.search(
            r'<script id="products-data" type="application/json">(.*?)</script>', html, re.S,
        )
        products = {product['id']: product for product in json.loads(match.group(1))}
        cement = products[self.cement.id]
        self.assertEqual(
            (cement['name'], cement['unit'], cement['decimals'], cement['capture_units']),
            (self.cement.name, 'kg', True, ['g']),
        )
        self.assertEqual(cement['presentations'], [{
            'id': self.sack.id, 'name': 'Bulto 50 kg', 'factor': '50', 'barcode': 'BULTO-50',
        }])
        soda = products[self.soda.id]
        self.assertEqual((soda['decimals'], soda['capture_units']), (False, []))

    def test_stock_intake_hides_inactive_presentations(self):
        self.box.is_active = False
        self.box.save()
        html = self.page('inventory:stock_intake')
        self.assertNotIn('Caja 24', html)

    def test_order_form_marks_which_products_admit_decimals(self):
        self.cement.name = "Cemento '); alert(1); ('"
        self.cement.save()
        html = self.page('logistics:order_create')
        self.assertShows(
            html,
            f'value="{self.cement.id}" data-unit="kg" data-decimals="1"',
            f'value="{self.soda.id}" data-unit="pza" data-decimals="0"',
        )
        scripts = ''.join(re.findall(r'<script[^>]*>(.*?)</script>', html, re.S))
        self.assertNotIn('Cemento', scripts)
        self.assertNotIn('Refresco', scripts)

    def test_order_detail(self):
        order = Order.objects.create(organization=self.org, customer=self.customer, number='ORD-Q')
        OrderItem.objects.create(
            organization=self.org, order=order, product=self.cement,
            quantity=D('2.500'), price=D('8'),
        )
        html = self.page('logistics:order_detail', order.pk)
        self.assertShows(html, '2.5 kg')
        self.assertNotIn('2.500', html)

    def make_sale(self, notes=''):
        sale = Sale.objects.create(
            organization=self.org, branch=self.branch, created_by=self.admin, notes=notes,
        )
        SaleItem.objects.create(
            organization=self.org, sale=sale, product=self.soda, presentation=self.box,
            unit_factor=D('24'), quantity=2, unit_price=D('200'),
        )
        SaleItem.objects.create(
            organization=self.org, sale=sale, product=self.cement,
            quantity=D('0.500'), unit_price=D('8'),
        )
        sale.calculate_total()
        return sale

    def test_sale_detail_shows_quantities_with_unit(self):
        sale = self.make_sale()
        html = self.page('sales:sale_detail', sale.pk)
        self.assertShows(html, '2 × Caja 24', '0.5 kg')
        self.assertNotIn('0.500', html)
        self.assertNotIn('Notas', html)

    def test_sale_detail_uses_product_unit_for_lines_without_label(self):
        sale = self.make_sale()
        SaleItem.objects.filter(sale=sale, product=self.cement).update(unit_label='')
        self.assertShows(self.page('sales:sale_detail', sale.pk), '0.5 kg')

    def test_sale_detail_shows_notes_without_offline_marker(self):
        sale = self.make_sale(
            'offline:abc-123\r\nDiferencia: en caja se cobró $1.00.\n<script>x()</script>',
        )
        html = self.page('sales:sale_detail', sale.pk)
        self.assertShows(
            html, 'Notas', 'Diferencia: en caja se cobró $1.00.<br>&lt;script&gt;x()&lt;/script&gt;',
        )
        self.assertNotIn('offline:abc-123', html)
        self.assertNotIn('<script>x()', html)

    def test_sale_detail_hides_a_bare_offline_marker(self):
        html = self.page('sales:sale_detail', self.make_sale('offline:abc-123').pk)
        self.assertNotIn('offline:abc-123', html)
        self.assertNotIn('Notas', html)

    def test_sale_detail_keeps_ordinary_notes(self):
        html = self.page('sales:sale_detail', self.make_sale('Entregar mañana\noffline: no').pk)
        self.assertShows(html, 'Entregar mañana<br>offline: no')

    def test_invoice_detail(self):
        sale = self.make_sale()
        sale.status = 'paid'
        sale.save()
        invoice = create_invoice_from_sale(sale, self.customer, self.org)
        html = self.page('finance:invoice_detail', invoice.pk)
        # 2 cajas de $200 con IVA: 344.83 sin IVA, 172.415 cada una.
        self.assertShows(html, '2 Caja 24', '0.5 kg', '$172.415<', '$6.90<')
        for raw in ('0.500', '172.415000', '6.900000'):
            self.assertNotIn(raw, html)

    def test_stock_alert_message_includes_unit(self):
        message = self.org.notification_set.filter(
            type='stock_alert', title__endswith='Cemento',
        ).first().message
        self.assertIn('tiene 0.139 kg, mínimo recomendado 5 kg', message)


class ReportTests(StockEntryTestCase):
    """Dos cajas de 24 refrescos cuentan como 48 piezas en todos los reportes."""

    def setUp(self):
        super().setUp()
        add_stock(self.soda, self.branch, 3)
        self.sale = Sale.objects.create(
            organization=self.org, branch=self.branch, created_by=self.admin,
        )
        SaleItem.objects.create(
            organization=self.org, sale=self.sale, product=self.soda, presentation=self.box,
            unit_factor=D('24'), quantity=2, unit_price=D('200.55'),
        )
        self.sale.calculate_total()
        self.sale.status = 'paid'
        self.sale.save()
        cache.clear()
        self.addCleanup(cache.clear)

    def test_reports_sum_base_quantity(self):
        report = ai.generar_reporte_ventas(self.org)['productos_top'][0]
        self.assertEqual((report['total_cantidad'], report['unidad']), (48, 'pza'))

        suggestion = next(
            row for row in
            ai.analizar_inventario_y_sugerir_compras(self.org)['sugerencias_compras']
            if row['producto_id'] == self.soda.id
        )
        self.assertEqual((suggestion['demanda_mensual'], suggestion['unidad']), (48, 'pza'))
        self.assertEqual(suggestion['nivel_reorden'], 72)

        recommendation = next(
            row for row in ai.recomendar_precios(self.org)['recomendaciones']
            if row['producto_id'] == self.soda.id
        )
        self.assertIn('Demanda alta', recommendation['justificacion'])

        stats = self.client.get(reverse('sales:api_sales_stats')).json()
        self.assertEqual(stats['top_products'][0]['total_quantity'], 48)

        with mock.patch('apps.sales.views.render') as render:
            render.return_value = self.client.get(reverse('inventory:stock_list'))
            self.client.get(reverse('sales:sales_analytics'))
        self.assertEqual(render.call_args.args[2]['top_products'][0]['total_quantity'], 48)

        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.context['top_products'][0]['total_qty'], 48)
        self.assertContains(response, '48 pza')

    def test_recent_sales_report_the_unit_sold(self):
        item = ai.obtener_ventas_recientes(self.org)['ventas'][0]['items'][0]
        self.assertEqual((item['cantidad'], item['unidad']), (2, 'Caja 24'))

    def test_low_stock_report_includes_unit(self):
        rows = ai.obtener_productos_bajo_stock(self.org)['productos_bajo_stock']
        row = next(row for row in rows if row['id'] == self.cement.id)
        self.assertEqual(row['unidad'], 'kg')

    def test_products_with_the_same_name_are_not_merged(self):
        twin = self.make_product('Refresco', base_unit='L')
        add_stock(twin, self.branch, 5)
        SaleItem.objects.create(
            organization=self.org, sale=self.sale, product=twin,
            quantity=D('1.500'), unit_price=D('10'),
        )
        top = self.client.get(reverse('dashboard')).context['top_products']
        self.assertEqual(
            [(row['total_qty'], row['product__base_unit']) for row in top],
            [(D('48'), 'pza'), (D('1.5'), 'L')],
        )

    def test_dashboard_revenue_keeps_cents(self):
        response = self.client.get(reverse('dashboard'))
        for key in ('revenue_today', 'revenue_week', 'revenue_month'):
            self.assertEqual(response.context[key], D('401.10'), key)
        self.assertContains(response, '$401.10')

    def test_dashboard_without_sales_today_shows_zero(self):
        Sale.objects.all().delete()
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.context['revenue_today'], None)
        self.assertContains(response, '$0.00')

    def test_dashboard_uses_the_local_date(self):
        # 20:00 del 15 de junio en México ya es día 16 en UTC.
        evening = datetime(2026, 6, 16, 2, 0, tzinfo=dt_timezone.utc)
        Sale.objects.filter(pk=self.sale.pk).update(created_at=evening)
        with mock.patch.object(timezone, 'now', return_value=evening):
            response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.context['sales_today'], 1)
