import json
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import DatabaseError
from django.forms import modelform_factory
from django.test import Client, TestCase
from django.urls import reverse

from apps.finance.models import Income
from apps.inventory.models import Product, ProductPresentation, Stock, StockMovement
from apps.sales.models import Sale, SaleItem, SalesPayment
from apps.sales.test_cart import CartTestCase
from apps.users.models import Branch, Membership, Organization
from apps.users.testing import TenantTestCase

User = get_user_model()


class PosApiTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(
            name='Test Org',
            rfc='XAXX010101000',
            razon_social='Test SA',
            regimen_fiscal='601',
            codigo_postal='01000',
        )
        self.branch = Branch.objects.create(
            organization=self.org,
            name='Sucursal Test',
            codigo_postal='01000',
            is_main=True,
        )
        self.user = User.objects.create_user(
            username='posuser',
            email='pos@test.com',
            password='TestPass123!',
        )
        Membership.objects.create(
            user=self.user,
            organization=self.org,
            role='branch_manager',
            branch=self.branch,
        )
        self.product = Product.objects.create(
            organization=self.org,
            name='Producto POS',
            sku='SKU-001',
            barcode='7501234567890',
            price=Decimal('100.00'),
            cost=Decimal('50.00'),
            tax_rate=Decimal('16.00'),
            is_taxable=True,
        )
        Stock.objects.create(
            organization=self.org,
            product=self.product,
            branch=self.branch,
            quantity=25,
        )
        self.client = Client()
        self.client.login(username='posuser', password='TestPass123!')

    def test_scan_product_by_barcode(self):
        response = self.client.post(
            reverse('sales:api_scan_product'),
            data=json.dumps({'barcode': '7501234567890'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload['product']['id'], self.product.id)

    def test_add_to_cart_checkout_flow(self):
        add_response = self.client.post(
            reverse('sales:api_add_to_cart'),
            data=json.dumps({
                'product_id': self.product.id,
                'quantity': 2,
                'sale_type': 'pos',
            }),
            content_type='application/json',
        )
        self.assertEqual(add_response.status_code, 200)
        cart = add_response.json()['cart']
        self.assertEqual(len(cart['items']), 1)
        self.assertEqual(cart['items'][0]['quantity'], 2)

        checkout_response = self.client.post(
            reverse('sales:api_checkout'),
            data=json.dumps({
                'payment_method': 'cash',
                'amount_paid': float(cart['total']),
                'sale_type': 'pos',
            }),
            content_type='application/json',
        )
        self.assertEqual(checkout_response.status_code, 200)
        self.assertTrue(checkout_response.json()['success'])

        self.assertEqual(self.product.stocks.get(branch=self.branch).quantity, 23)

    def test_products_cache_includes_tax_fields(self):
        response = self.client.get(reverse('sales:api_products_cache'))
        self.assertEqual(response.status_code, 200)
        products = response.json()['products']
        self.assertEqual(len(products), 1)
        self.assertIn('tax_rate', products[0])
        self.assertIn('is_taxable', products[0])

    def test_inventory_add_stock_by_barcode(self):
        response = self.client.post(
            reverse('inventory:api_add_stock'),
            data=json.dumps({'barcode': '7501234567890', 'quantity': 5}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload['success'])
        self.assertEqual(payload['new_quantity'], 30)


class OfflineSyncTests(TenantTestCase):
    def sync(self, offline_id, *quantities):
        sale = {
            'offline_id': offline_id,
            'amount_paid': 100,
            'payment_method': 'card',
            'items': [{'product_id': self.product.id, 'quantity': q} for q in quantities],
        }
        response = self.client.post(
            reverse('sales:api_sync_offline'),
            data=json.dumps({'sales': [sale]}),
            content_type='application/json',
        )
        return response.json()['results'][0]

    def test_income_matches_sale_total(self):
        result = self.sync('off-1', 1)
        sale = Sale.objects.get(pk=result['sale_id'])
        self.assertEqual(sale.status, 'paid')
        self.assertEqual([i.amount for i in sale.incomes.all()], [Decimal('100.00')])
        self.assertEqual(sale.payments.get().method, 'card_debit')

    def test_resending_same_sale_does_not_duplicate(self):
        first = self.sync('off-1', 1)
        second = self.sync('off-1', 1)
        self.assertTrue(second['success'])
        self.assertEqual(second['sale_id'], first['sale_id'])
        self.assertEqual(Sale.objects.count(), 1)
        self.assertEqual(self.stock_quantity(), 9)

    def test_failed_sale_leaves_nothing_behind(self):
        result = self.sync('off-1', 1, 999)
        self.assertFalse(result['success'])
        self.assertEqual(Sale.objects.count(), 0)
        self.assertEqual(Income.objects.count(), 0)
        self.assertEqual(self.stock_quantity(), 10)

    def test_non_positive_quantity_is_rejected(self):
        result = self.sync('off-1', -5)
        self.assertFalse(result['success'])
        self.assertEqual(self.stock_quantity(), 10)


class OfflineSyncLineTests(CartTestCase):
    def sale(self, items, offline_id='off-1', **fields):
        return {'offline_id': offline_id, 'items': items, **fields}

    def line(self, product, **fields):
        return {'product_id': product.id, **fields}

    def one_soda(self, offline_id='off-1', **fields):
        return self.sale([self.line(self.soda, quantity=1)], offline_id, **fields)

    def sync_all(self, *sales):
        response = self.post('api_sync_offline', {'sales': list(sales)})
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['results']

    def sync_ok(self, sale):
        result = self.sync_all(sale)[0]
        self.assertTrue(result['success'], result)
        return Sale.objects.get(pk=result['sale_id'])

    def assertNothingWritten(self):
        for model in (Sale, SaleItem, SalesPayment, StockMovement, Income):
            self.assertEqual(model.objects.count(), 0, model.__name__)
        self.assertEqual(self.stock_of(self.soda), Decimal('100'))
        self.assertEqual(self.stock_of(self.ham), Decimal('5'))

    def assertSaleFails(self, sale, message=''):
        result = self.sync_all(sale)[0]
        self.assertFalse(result['success'], result)
        self.assertIn(message, result['error'])
        self.assertNothingWritten()
        return result

    def test_offline_equals_online(self):
        self.add_ok(self.ham, amount=25)
        self.add_ok(self.ham, quantity='0.250')
        self.add_ok(self.soda, quantity=3)
        self.add_ok(self.soda, presentation_id=self.box.id, quantity=1)
        self.assertEqual(self.checkout().status_code, 200)
        online = Sale.objects.get()

        offline = self.sync_ok(self.sale([
            # La cola manda también la cantidad que calculó la caja.
            self.line(self.ham, quantity=0.139, amount=25),
            self.line(self.ham, quantity=0.25),
            self.line(self.soda, quantity=3),
            self.line(self.soda, presentation_id=self.box.id, quantity=1),
        ]))

        self.assertEqual((offline.total, offline.tax), (online.total, online.tax))
        fields = (
            'product_id', 'presentation_id', 'quantity', 'unit_label', 'unit_factor',
            'base_quantity', 'requested_amount', 'unit_price', 'tax_amount', 'total',
        )
        self.assertEqual(
            list(offline.items.order_by('id').values_list(*fields)),
            list(online.items.order_by('id').values_list(*fields)),
        )
        self.assertEqual(self.stock_of(self.soda), Decimal('100') - 2 * (3 + 24))
        self.assertEqual(self.stock_of(self.ham), Decimal('5') - 2 * Decimal('0.389'))
        self.assertEqual(offline.notes, 'offline:off-1')

    def test_mixed_sale_offline_equals_online(self):
        """Cada línea se registra con su tipo de precio, no con el último de la venta."""
        steps = (
            (self.soda, 'pos', {'quantity': 3}),
            (self.ham, 'wholesale', {'amount': 25}),
            (self.soda, 'wholesale', {'presentation_id': self.box.id, 'quantity': 1}),
            (self.ham, 'pos', {'quantity': '0.250'}),
        )
        for product, sale_type, fields in steps:
            self.add_ok(product, sale_type=sale_type, **fields)
        self.assertEqual(self.checkout(sale_type='wholesale').status_code, 200)
        online = Sale.objects.get()

        offline = self.sync_ok(self.sale(
            [self.line(product, sale_type=sale_type, **fields)
             for product, sale_type, fields in steps],
            sale_type='wholesale',
        ))

        self.assertEqual(
            (offline.total, offline.tax, offline.type),
            (online.total, online.tax, online.type),
        )
        self.assertEqual(offline.total, Decimal('316.00'))
        fields = ('quantity', 'base_quantity', 'unit_price', 'tax_amount', 'total')
        self.assertEqual(
            list(offline.items.order_by('id').values_list(*fields)),
            list(online.items.order_by('id').values_list(*fields)),
        )

    def test_lines_without_sale_type_use_the_one_of_the_sale(self):
        sale = self.sync_ok(self.sale([
            self.line(self.soda, quantity=1),
            self.line(self.ham, quantity=1, sale_type=None),
            self.line(self.soda, presentation_id=self.box.id, quantity=1, sale_type=''),
            self.line(self.soda, quantity=2, sale_type='pos'),
        ], sale_type='wholesale'))
        self.assertEqual(
            list(sale.items.order_by('id').values_list('unit_price', flat=True)),
            [Decimal('9.00'), Decimal('162.00'), Decimal('216.00'), Decimal('10.00')],
        )

    def test_invalid_line_sale_type_rejects_only_that_sale(self):
        good = self.line(self.ham, quantity=1)
        for value in ('regalo', 'POS', 0, 5, True, False, [], {}, ['pos']):
            with self.subTest(value=value):
                self.assertSaleFails(self.sale(
                    [good, self.line(self.soda, quantity=1, sale_type=value)],
                ), 'Tipo de venta')
        results = self.sync_all(
            self.sale([self.line(self.soda, quantity=1, sale_type='regalo')], 'a'),
            self.one_soda('b'),
        )
        self.assertEqual([result['success'] for result in results], [False, True])

    def test_wholesale_matches_unit_price(self):
        sale = self.sync_ok(self.sale(
            [self.line(self.soda, presentation_id=self.box.id, quantity=1)],
            sale_type='wholesale',
        ))
        self.assertEqual((sale.type, sale.total), ('wholesale', Decimal('216.00')))

    def test_legacy_payload(self):
        sale = self.sync_ok(self.sale([self.line(self.soda, quantity=2)]))
        item = sale.items.get()
        self.assertEqual(
            (item.presentation, item.unit_label, item.base_quantity, sale.total),
            (None, 'pza', Decimal('2'), Decimal('20.00')),
        )
        self.assertEqual(sale.notes, 'offline:off-1')

    def test_amount_line_keeps_amount_after_price_change(self):
        Product.objects.filter(pk=self.ham.pk).update(price=Decimal('200'))
        sale = self.sync_ok(self.sale(
            [self.line(self.ham, quantity=0.139, amount=25)], charged_total=25,
        ))
        item = sale.items.get()
        self.assertEqual(
            (item.total, item.requested_amount, item.unit_price, item.quantity),
            (Decimal('25.00'), Decimal('25.00'), Decimal('200.00'), Decimal('0.125')),
        )
        self.assertEqual(self.stock_of(self.ham), Decimal('4.875'))
        self.assertEqual(sale.notes, 'offline:off-1')

    def test_total_difference_is_noted_and_resend_still_deduplicated(self):
        queued = self.sale(
            [self.line(self.soda, quantity=2)], charged_total=18, amount_paid=20, change=2,
        )
        sale = self.sync_ok(queued)
        self.assertTrue(sale.notes.startswith('offline:off-1\n'), sale.notes)
        self.assertIn('Diferencia', sale.notes)
        self.assertIn('$18.00', sale.notes)
        self.assertIn('$20.00', sale.notes)
        self.assertEqual(
            (sale.total, sale.paid_amount, sale.change_amount),
            (Decimal('20.00'), Decimal('20.00'), Decimal('2.00')),
        )
        self.assertEqual(self.sync_ok(queued).pk, sale.pk)
        self.assertEqual(Sale.objects.count(), 1)
        self.assertEqual(self.stock_of(self.soda), Decimal('98'))

    def edit_notes_in_admin(self, sale, notes):
        """Guarda las notas como el formulario del admin: el navegador manda \\r\\n."""
        form = modelform_factory(Sale, fields=['notes'])({'notes': notes}, instance=sale)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        sale.refresh_from_db()
        self.assertIn('\r\n', sale.notes)

    def assertResendIsDeduplicated(self, queued, sale):
        self.assertEqual(self.sync_ok(queued).pk, sale.pk)
        self.assertEqual(Sale.objects.count(), 1)
        self.assertEqual(Income.objects.count(), 1)
        self.assertEqual(self.stock_of(self.soda), Decimal('99'))

    def test_resend_after_difference_note_is_saved_in_admin(self):
        queued = self.one_soda(charged_total=1)
        sale = self.sync_ok(queued)
        self.edit_notes_in_admin(sale, sale.notes.replace('\n', '\r\n'))
        self.assertResendIsDeduplicated(queued, sale)

    def test_resend_after_a_line_is_added_to_a_plain_marker(self):
        queued = self.one_soda()
        sale = self.sync_ok(queued)
        self.edit_notes_in_admin(sale, sale.notes + '\r\nRevisada')
        self.assertResendIsDeduplicated(queued, sale)

    def test_equal_charged_total_adds_no_note(self):
        # La caja suma con números de JavaScript.
        sale = self.sync_ok(self.sale(
            [self.line(self.soda, quantity=2)], charged_total=19.999999999999996,
        ))
        self.assertEqual(sale.notes, 'offline:off-1')

    def test_without_amount_paid_the_charged_total_was_paid(self):
        sale = self.sync_ok(self.sale([self.line(self.soda, quantity=2)], charged_total=18))
        self.assertEqual(sale.paid_amount, Decimal('18.00'))
        self.assertEqual(sale.payments.get().amount, Decimal('18.00'))

    def test_money_is_rounded_to_cents(self):
        sale = self.sync_ok(self.one_soda(amount_paid='20.005', change='10.005'))
        self.assertEqual(
            (sale.paid_amount, sale.change_amount), (Decimal('20.01'), Decimal('10.01')),
        )

    def test_similar_offline_ids_are_different_sales(self):
        ids = ['off-10', 'off-1', 'OFF-1', 'off-_', 'off-%', 'off-1 Diferencia']
        sales = [self.one_soda(offline_id, charged_total=1) for offline_id in ids]
        first = [result['sale_id'] for result in self.sync_all(*sales)]
        self.assertEqual(len(set(first)), len(ids))
        self.assertEqual([result['sale_id'] for result in self.sync_all(*sales)], first)
        self.assertEqual(Sale.objects.count(), len(ids))

    def test_invalid_offline_id_is_rejected(self):
        self.sync_ok(self.one_soda(charged_total=1))
        invalid = [
            None, '', 5, True, ['a'], {'a': 1}, float('nan'), 'x' * 101,
            'off-1\nDiferencia', 'off-1\n', 'a\rb', 'a\x00b', 'a b', '\ud800',
        ]
        for offline_id in invalid:
            with self.subTest(offline_id=offline_id):
                response = self.post('api_sync_offline', {'sales': [self.one_soda(offline_id)]})
                self.assertEqual(response.status_code, 200)
                # La respuesta debe ser JSON que el navegador pueda leer (sin NaN).
                self.assertNotIn(b'NaN', response.content)
                result = response.json()['results'][0]
                self.assertFalse(result['success'], result)
                self.assertIn('sin conexión', result['error'])
        missing = {'items': [self.line(self.soda, quantity=1)]}
        self.assertFalse(self.sync_all(missing)[0]['success'])
        self.assertEqual(Sale.objects.count(), 1)

    def test_longest_offline_id_is_accepted(self):
        self.sync_ok(self.one_soda('x' * 100))

    # La caja anota la sucursal donde cobró; el servidor no registra la venta en otra

    def switch_to_another_branch(self):
        other = Branch.objects.create(organization=self.org, name='Sucursal 2')
        # Otra pestaña cambió la sucursal activa de la sesión.
        self.assertEqual(self.post('api_switch_branch', {'branch_id': other.id}).status_code, 200)
        return other

    def test_sale_saved_for_another_branch_is_rejected_and_writes_nothing(self):
        self.switch_to_another_branch()
        result = self.sync_all(self.one_soda(branch_id=self.branch.id))[0]
        self.assertFalse(result['success'], result)
        self.assertEqual(result['offline_id'], 'off-1')
        for text in ('otra sucursal', 'Cambia a esa sucursal'):
            self.assertIn(text, result['error'])
        self.assertNothingWritten()

    def test_sale_saved_for_the_active_branch_is_registered_there(self):
        for branch_id in (self.branch.id, str(self.branch.id)):
            with self.subTest(branch_id=branch_id):
                sale = self.sync_ok(self.one_soda(f'off-{branch_id}', branch_id=branch_id))
                self.assertEqual(sale.branch, self.branch)

    def test_sale_without_branch_goes_to_the_active_branch(self):
        # Las ventas guardadas por la caja anterior no la indican.
        other = self.switch_to_another_branch()
        Stock.objects.create(
            organization=self.org, product=self.soda, branch=other, quantity=Decimal('50'),
            min_quantity=0,
        )
        for index, fields in enumerate(({}, {'branch_id': None})):
            with self.subTest(fields=fields):
                sale = self.sync_ok(self.one_soda(f'old-{index}', **fields))
                self.assertEqual(sale.branch, other)

    def test_sale_already_registered_is_confirmed_even_if_the_branch_changed(self):
        sale = self.sync_ok(self.one_soda(branch_id=self.branch.id))
        self.switch_to_another_branch()
        result = self.sync_all(self.one_soda(branch_id=self.branch.id))[0]
        self.assertEqual((result['success'], result['sale_id']), (True, sale.id))
        self.assertEqual(Sale.objects.count(), 1)

    def test_invalid_branch_id_is_an_error_of_that_sale(self):
        invalid = ['abc', '', ' 1', '1.5', True, False, [1], {'id': 1}, 0, -1, 1.5,
                   10 ** 30, float('nan'), float('inf')]
        good = self.one_soda('good')
        for branch_id in invalid:
            with self.subTest(branch_id=branch_id):
                response = self.post('api_sync_offline', {
                    'sales': [self.one_soda('bad', branch_id=branch_id), good],
                })
                self.assertEqual(response.status_code, 200, response.content)
                self.assertNotIn(b'NaN', response.content)
                bad, ok = response.json()['results']
                self.assertFalse(bad['success'], bad)
                self.assertIn('Sucursal', bad['error'])
                self.assertTrue(ok['success'], ok)
                Sale.objects.filter(pk=ok['sale_id']).delete()
        self.assertFalse(Sale.objects.filter(notes='offline:bad').exists())

    def test_inactive_presentation_or_product_writes_nothing(self):
        good = self.line(self.ham, quantity=1)
        ProductPresentation.objects.filter(pk=self.box.pk).update(is_active=False)
        self.assertSaleFails(self.sale([
            good, self.line(self.soda, presentation_id=self.box.id, quantity=1),
        ]), 'presentación de Refresco')
        Product.objects.filter(pk=self.soda.pk).update(is_active=False)
        self.assertSaleFails(
            self.sale([good, self.line(self.soda, quantity=1)]), 'Producto no encontrado',
        )

    def test_foreign_presentation_or_product_writes_nothing(self):
        other_org = Organization.objects.create(
            name='Otra', rfc='XEXX010101000', razon_social='Otra SA',
            regimen_fiscal='601', codigo_postal='01000',
        )
        foreign = Product.objects.create(organization=other_org, name='Ajeno', price=Decimal('1'))
        foreign_box = self.make_presentation(foreign, name='Caja', factor=Decimal('2'))
        for line in (
            self.line(foreign, quantity=1),
            self.line(self.soda, presentation_id=foreign_box.id, quantity=1),
            self.line(self.ham, presentation_id=self.box.id, quantity=1),
        ):
            with self.subTest(line=line):
                self.assertSaleFails(self.sale([line]))

    def test_malformed_lines_write_nothing(self):
        huge = ('1e1000000', '1e999999999999999999999', 10 ** 30, float('inf'), float('nan'))
        bad = [
            {}, {'quantity': 1}, {'product_id': None, 'quantity': 1},
            {'product_id': [1], 'quantity': 1}, {'product_id': 10 ** 30, 'quantity': 1},
            self.line(self.soda), self.line(self.soda, quantity=None),
            self.line(self.soda, quantity=[1]), self.line(self.soda, quantity={}),
            self.line(self.soda, quantity=True), self.line(self.soda, quantity='1.5'),
            self.line(self.soda, quantity=0),
            self.line(self.soda, presentation_id='abc', quantity=1),
            self.line(self.soda, presentation_id=0, quantity=1),
            self.line(self.soda, presentation_id=[1], quantity=1),
            self.line(self.soda, presentation_id=999999, quantity=1),
            self.line(self.soda, presentation_id=self.box.id, quantity='1.5'),
            self.line(self.soda, quantity=1, amount=10),
            self.line(self.ham, amount=0), self.line(self.ham, amount=-5),
            self.line(self.ham, amount=''), self.line(self.ham, amount=[]),
            self.line(self.ham, amount=True), self.line(self.ham, amount='0.05'),
            *(self.line(self.soda, quantity=value) for value in huge),
            *(self.line(self.ham, amount=value) for value in huge),
        ]
        good = self.line(self.ham, quantity=1)
        for line in bad:
            with self.subTest(line=line):
                self.assertSaleFails(self.sale([good, line]))

    def test_malformed_sale_fields_write_nothing(self):
        for items in (None, [], {}, 5, 'abc', [5], [None], [[1]]):
            with self.subTest(items=items):
                self.assertSaleFails(self.sale(items))
        for fields in (
            {'charged_total': 'abc'}, {'charged_total': -1}, {'charged_total': []},
            {'charged_total': True}, {'charged_total': float('nan')},
            {'charged_total': '1e1000000'}, {'sale_type': {}}, {'sale_type': 'regalo'},
            {'payment_method': []}, {'payment_method': 'oro'},
        ):
            with self.subTest(fields=fields):
                self.assertSaleFails(self.one_soda(**fields))

    def test_bad_sales_list_is_a_400(self):
        for payload in ({}, {'sales': None}, {'sales': {}}, {'sales': 'x'}, {'sales': [None]}):
            with self.subTest(payload=payload):
                response = self.post('api_sync_offline', payload)
                self.assertEqual(response.status_code, 400)
                self.assertIn('error', response.json())

    def test_one_failed_sale_does_not_stop_the_others(self):
        results = self.sync_all(
            self.sale([self.line(self.soda, quantity=1000)], 'a'), self.one_soda('b'),
        )
        self.assertEqual([result['success'] for result in results], [False, True])
        self.assertEqual(self.stock_of(self.soda), Decimal('99'))

    def test_unexpected_error_is_not_shown_and_writes_nothing(self):
        failure = patch('apps.sales.views.move_stock', side_effect=DatabaseError('secret detail'))
        with failure, self.assertLogs('apps.sales.views', 'ERROR'):
            result = self.assertSaleFails(self.one_soda(), 'No se pudo registrar la venta')
        self.assertNotIn('secret', result['error'])

    def test_organization_lock_allows_concurrent_checkouts(self):
        with patch.object(
            Organization.objects, 'select_for_update',
            wraps=Organization.objects.select_for_update,
        ) as lock:
            self.sync_ok(self.one_soda())
        lock.assert_called_once_with(no_key=True)


class TaxInclusiveLineTests(TenantTestCase):
    def line(self, **fields):
        sale = Sale.objects.create(organization=self.org, branch=self.branch, created_by=self.admin)
        return SaleItem.objects.create(
            organization=self.org, sale=sale, product=self.product, **fields,
        )

    def amounts(self, item):
        item.refresh_from_db()
        return item.subtotal, item.tax_amount, item.total

    def test_new_line_includes_tax(self):
        item = self.line(unit_price=Decimal('116'), tax_rate=Decimal('16'))
        self.assertTrue(item.price_includes_tax)
        self.assertEqual(
            self.amounts(item), (Decimal('100.00'), Decimal('16.00'), Decimal('116.00')),
        )
        item.sale.calculate_total()
        self.assertEqual(item.sale.total, Decimal('116.00'))

    def test_new_line_rounds_half_up_and_subtracts_discount(self):
        item = self.line(
            quantity=Decimal('0.125'), unit_price=Decimal('100.20'), discount_amount=Decimal('0.53'),
        )
        # 100.20 x 0.125 = 12.525 -> 12.53; menos 0.53.
        self.assertEqual(
            self.amounts(item), (Decimal('10.34'), Decimal('1.66'), Decimal('12.00')),
        )

    def test_sale_by_amount_charges_exactly_that_amount(self):
        item = self.line(
            quantity=Decimal('0.333'), unit_price=Decimal('30'), requested_amount=Decimal('10'),
        )
        self.assertEqual(item.total, Decimal('10.00'))

    def test_legacy_line_keeps_formula(self):
        item = self.line(unit_price=Decimal('100'), price_includes_tax=False)
        item.save()
        item.refresh_from_db()
        item.save()
        self.assertEqual(
            self.amounts(item), (Decimal('100.00'), Decimal('16.00'), Decimal('116.00')),
        )
        self.assertFalse(item.price_includes_tax)

    def test_discount_larger_than_amount_is_a_validation_error(self):
        item = self.line(unit_price=Decimal('100'))
        item.discount_amount = Decimal('101')
        with self.assertRaises(ValidationError):
            item.full_clean()

    def test_repricing_a_legacy_cart_line_does_not_add_tax_again(self):
        item = self.line(unit_price=Decimal('100'), price_includes_tax=False)
        session = self.client.session
        session['current_sale'] = item.sale_id
        session.save()
        response = self.client.post(
            reverse('sales:api_add_to_cart'),
            data=json.dumps({'product_id': self.product.id, 'quantity': 1}),
            content_type='application/json',
        )
        self.assertEqual(response.json()['cart']['total'], 200)

    def test_dashboard_product_revenue_includes_tax(self):
        product = Product.objects.create(organization=self.org, name='P', price=Decimal('116'))
        self.paid_sale(product)
        cache.clear()
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.context['top_products'][0]['total_revenue'], Decimal('116'))


class SaleCancelTests(TenantTestCase):
    def test_cancel_reverses_income(self):
        sale = self.paid_sale()
        self.client.post(reverse('sales:sale_cancel', args=[sale.pk]))
        sale.refresh_from_db()
        self.assertEqual(sale.status, 'cancelled')
        self.assertEqual(sum(i.amount for i in Income.objects.all()), 0)

    def test_cancelling_twice_reverses_only_once(self):
        sale = self.paid_sale()
        url = reverse('sales:sale_cancel', args=[sale.pk])
        self.client.post(url)
        self.client.post(url)
        self.assertEqual(Income.objects.count(), 2)
