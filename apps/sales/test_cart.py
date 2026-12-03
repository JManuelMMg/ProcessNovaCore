import json
from decimal import Decimal

from django.db import transaction
from django.urls import reverse

from apps.finance.models import Income
from apps.inventory.models import Product, ProductPresentation, Stock, StockMovement
from apps.inventory.services import StockError, lock_stock
from apps.inventory.units import QuantityError
from apps.logistics.models import Order, OrderItem
from apps.sales.cart import build_line, resolve_code, unit_price_for
from apps.sales.models import Sale, SaleItem, SalesPayment
from apps.users.models import Organization
from apps.users.testing import TenantTestCase

D = Decimal


class CartTestCase(TenantTestCase):
    """Un producto por pieza (10 en stock), jamón por kilo (5) y una caja de 24."""

    def setUp(self):
        super().setUp()
        self.ham = self.make_product('Jamón', D('180'), '5', base_unit='kg', barcode='JAM-1')
        self.soda = self.make_product('Refresco', D('10'), '100', barcode='SODA-1')
        self.box = self.make_presentation(self.soda, name='Caja 24', factor=D('24'), barcode='BOX-24')

    def make_product(self, name, price, stock, **fields):
        product = Product.objects.create(
            organization=self.org, name=name, price=price, **fields,
        )
        Stock.objects.create(
            organization=self.org, product=product, branch=self.branch,
            quantity=D(stock), min_quantity=0,
        )
        return product

    def make_presentation(self, product, **fields):
        return ProductPresentation.objects.create(
            organization=product.organization, product=product, **fields,
        )

    def post(self, name, payload=None, client=None):
        body = payload if isinstance(payload, (str, bytes)) else json.dumps(payload or {})
        return (client or self.client).post(
            reverse(f'sales:{name}'), data=body, content_type='application/json',
        )

    def add(self, product, **fields):
        return self.post('api_add_to_cart', {'product_id': product.id, **fields})

    def add_ok(self, product, **fields):
        response = self.add(product, **fields)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def update(self, item_id, **fields):
        return self.post('api_update_item_quantity', {'item_id': item_id, **fields})

    def checkout(self, **fields):
        return self.post('api_checkout', fields)

    def stock_of(self, product):
        return Stock.objects.get(product=product, branch=self.branch).quantity

    def cancel(self, sale):
        self.client.post(reverse('sales:sale_cancel', args=[sale.pk]))
        sale.refresh_from_db()
        self.assertEqual(sale.status, 'cancelled')


class SaleByAmountTests(CartTestCase):
    def test_sale_by_amount(self):
        data = self.add_ok(self.ham, amount=25)
        line = data['cart']['items'][0]
        self.assertEqual(line['total'], 25.0)
        self.assertEqual(line['quantity'], 0.139)
        self.assertEqual(line['requested_amount'], 25.0)
        self.assertEqual(data['cart']['total'], 25.0)

        self.assertEqual(self.checkout().status_code, 200)
        item = SaleItem.objects.get()
        self.assertEqual(item.total, D('25.00'))
        self.assertEqual(item.base_quantity, D('0.139'))
        self.assertEqual(Sale.objects.get().total, D('25.00'))
        self.assertEqual(self.stock_of(self.ham), D('4.861'))
        movement = StockMovement.objects.get()
        self.assertEqual(
            (movement.quantity, movement.quantity_before, movement.quantity_after),
            (D('0.139'), D('5'), D('4.861')),
        )

    def test_amount_with_comma_is_accepted(self):
        line = self.add_ok(self.ham, amount='25,50')['cart']['items'][0]
        self.assertEqual(line['total'], 25.5)

    def test_amount_rejected_for_pieces(self):
        response = self.add(self.soda, amount=25)
        self.assertEqual(response.status_code, 400)
        self.assertIn('monto', response.json()['error'])
        self.assertEqual(Sale.objects.count(), 0)

    def test_amount_rejected_with_presentation(self):
        sack = self.make_presentation(self.ham, name='Pieza entera', factor=D('3'))
        response = self.add(self.ham, presentation_id=sack.id, amount=25)
        self.assertEqual(response.status_code, 400)
        self.assertIn('monto', response.json()['error'])
        self.assertEqual(Sale.objects.count(), 0)

    def test_amount_too_small_zero_price_and_not_enough_stock(self):
        free = self.make_product('Sin precio', D('0'), '5', base_unit='kg')
        for product, amount in ((self.ham, '0.05'), (free, 10), (self.ham, 10000)):
            with self.subTest(product=product.name, amount=amount):
                self.assertEqual(self.add(product, amount=amount).status_code, 400)
        self.assertEqual(SaleItem.objects.count(), 0)

    def test_amount_lines_are_not_merged(self):
        self.add_ok(self.ham, amount=25)
        cart = self.add_ok(self.ham, amount=25)['cart']
        self.assertEqual(len(cart['items']), 2)
        self.assertEqual(cart['total'], 50.0)

    def test_normal_line_does_not_merge_into_amount_line(self):
        self.add_ok(self.ham, amount=25)
        cart = self.add_ok(self.ham, quantity='0.5')['cart']
        self.assertEqual([i['requested_amount'] for i in cart['items']], [25.0, None])
        self.assertEqual(cart['total'], 115.0)

    def test_set_quantity_turns_amount_line_into_normal_line(self):
        item_id = self.add_ok(self.ham, amount=25)['item']['id']
        response = self.update(item_id, quantity=250, capture_unit='g')
        self.assertEqual(response.status_code, 200)
        line = response.json()['cart']['items'][0]
        self.assertIsNone(line['requested_amount'])
        self.assertEqual((line['quantity'], line['total']), (0.25, 45.0))
        item = SaleItem.objects.get()
        self.assertEqual((item.requested_amount, item.base_quantity), (None, D('0.250')))

    def test_delta_turns_amount_line_into_normal_line(self):
        item_id = self.add_ok(self.ham, amount=25)['item']['id']
        line = self.update(item_id, delta=1).json()['cart']['items'][0]
        self.assertIsNone(line['requested_amount'])
        self.assertEqual((line['quantity'], line['total']), (1.139, 205.02))

    def test_zero_delta_keeps_amount_line(self):
        item_id = self.add_ok(self.ham, amount=25)['item']['id']
        line = self.update(item_id, delta=0).json()['cart']['items'][0]
        self.assertEqual((line['requested_amount'], line['total']), (25.0, 25.0))

    def assertSameQuantityKeepsAmountLine(self, **resent):
        item_id = self.add_ok(self.ham, amount=25)['item']['id']
        fields = ('quantity', 'requested_amount', 'unit_price', 'subtotal', 'tax_amount', 'total')
        before = SaleItem.objects.values(*fields).get()
        response = self.update(item_id, **resent)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(response.json()['success'])
        cart = response.json()['cart']
        self.assertEqual(cart['total'], 25.0)
        self.assertEqual(cart['items'][0]['requested_amount'], 25.0)
        self.assertEqual(SaleItem.objects.values(*fields).get(), before)

    def test_resending_same_quantity_keeps_amount_line(self):
        self.assertSameQuantityKeepsAmountLine(quantity='0.139')

    def test_resending_same_quantity_in_grams_keeps_amount_line(self):
        self.assertSameQuantityKeepsAmountLine(quantity='139', capture_unit='g')

    def test_sale_type_change_keeps_requested_amount(self):
        self.add_ok(self.ham, amount=25)
        self.ham.price = D('200')
        self.ham.save()
        cart = self.add_ok(self.ham, quantity=1, sale_type='wholesale')['cart']
        self.assertEqual([i['total'] for i in cart['items']], [25.0, 180.0])
        self.assertEqual(self.checkout(sale_type='wholesale').status_code, 200)
        amount_line = SaleItem.objects.order_by('id').first()
        self.assertEqual(
            (amount_line.total, amount_line.quantity, amount_line.unit_price),
            (D('25.00'), D('0.139'), D('180.00')),
        )


class PresentationTests(CartTestCase):
    def test_presentation_moves_base_stock(self):
        line = self.add_ok(self.soda, presentation_id=self.box.id, quantity=2)['cart']['items'][0]
        self.assertEqual(line['presentation_id'], self.box.id)
        self.assertEqual((line['unit_label'], line['unit_price']), ('Caja 24', 240.0))
        self.assertFalse(line['allows_decimals'])

        self.assertEqual(self.checkout().status_code, 200)
        item = SaleItem.objects.get()
        self.assertEqual((item.unit_factor, item.base_quantity), (D('24'), D('48')))
        self.assertEqual(self.stock_of(self.soda), D('52'))
        self.assertEqual(StockMovement.objects.get().quantity, D('48'))

        self.cancel(Sale.objects.get())
        self.assertEqual(self.stock_of(self.soda), D('100'))
        returned = StockMovement.objects.get(type='return')
        self.assertEqual(returned.quantity, D('48'))

    def test_combined_lines_cannot_exceed_stock(self):
        Stock.objects.filter(product=self.soda).update(quantity=30)
        self.add_ok(self.soda, presentation_id=self.box.id, quantity=1)
        response = self.add(self.soda, quantity=7)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['error'], 'Stock insuficiente. Disponible: 30')
        self.assertEqual(response.json()['available'], 30)
        self.assertEqual(self.stock_of(self.soda), D('30'))
        self.assertEqual(SaleItem.objects.count(), 1)

    def test_checkout_checks_stock_of_all_lines_together(self):
        self.add_ok(self.soda, presentation_id=self.box.id, quantity=1)
        self.add_ok(self.soda, quantity=6)
        self.add_ok(self.product, quantity=1)
        Stock.objects.filter(product=self.soda).update(quantity=29)
        response = self.checkout()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()['error'], 'Stock insuficiente para Refresco. Disponible: 29',
        )
        self.assertEqual((self.stock_of(self.soda), self.stock_quantity()), (D('29'), D('10')))
        self.assertEqual(StockMovement.objects.count(), 0)
        self.assertEqual(SalesPayment.objects.count(), 0)
        self.assertEqual(Sale.objects.get().status, 'draft')

    def test_same_product_and_presentation_merge(self):
        self.add_ok(self.soda, presentation_id=self.box.id)
        self.add_ok(self.soda, quantity=2)
        self.add_ok(self.soda, presentation_id=self.box.id)
        cart = self.add_ok(self.soda, quantity=3)['cart']
        self.assertEqual(
            [(i['presentation_id'], i['quantity']) for i in cart['items']],
            [(self.box.id, 2), (None, 5)],
        )
        self.assertEqual(cart['total'], 530.0)

    def test_merge_uses_current_presentation_data(self):
        self.add_ok(self.soda, presentation_id=self.box.id)
        self.box.factor = D('12')
        self.box.save()
        self.add_ok(self.soda, presentation_id=self.box.id)
        item = SaleItem.objects.get()
        self.assertEqual(
            (item.unit_factor, item.unit_price, item.base_quantity),
            (D('12'), D('120'), D('24')),
        )

    def test_presentation_quantity_must_be_whole(self):
        for fields in ({'quantity': '1.5'}, {'quantity': 1, 'capture_unit': 'g'}):
            with self.subTest(**fields):
                response = self.add(self.soda, presentation_id=self.box.id, **fields)
                self.assertEqual(response.status_code, 400)
        self.assertEqual(SaleItem.objects.count(), 0)

    def test_fraction_of_a_piece_is_rejected(self):
        half = self.make_presentation(self.soda, name='Medio', factor=D('0.5'))
        self.assertEqual(self.add(self.soda, presentation_id=half.id).status_code, 400)

    def test_presentation_must_belong_to_product_and_be_active(self):
        other_org = Organization.objects.create(
            name='Otra', rfc='XEXX010101000', razon_social='Otra SA',
            regimen_fiscal='601', codigo_postal='01000',
        )
        foreign = Product.objects.create(organization=other_org, name='Ajeno', price=D('1'))
        ids = [
            self.make_presentation(self.ham, name='De otro producto', factor=D('2')).id,
            self.make_presentation(foreign, name='Ajena', factor=D('2')).id,
            self.make_presentation(self.soda, name='Baja', factor=D('2'), is_active=False).id,
            999999,
        ]
        for presentation_id in ids:
            with self.subTest(presentation_id=presentation_id):
                response = self.add(self.soda, presentation_id=presentation_id)
                self.assertEqual(response.status_code, 400)
                self.assertTrue(response.json()['error'])
        self.assertEqual(Sale.objects.count(), 0)

    def test_deactivated_after_adding_blocks_checkout_and_changes(self):
        for target in ('presentation', 'product'):
            with self.subTest(target=target):
                self.post('api_clear_cart')
                item_id = self.add_ok(self.soda, presentation_id=self.box.id)['item']['id']
                obj = self.box if target == 'presentation' else self.soda
                obj.is_active = False
                obj.save()
                for response in (self.checkout(), self.update(item_id, delta=1)):
                    self.assertEqual(response.status_code, 400)
                    self.assertIn('disponible', response.json()['error'])
                self.assertEqual(self.stock_of(self.soda), D('100'))
                self.assertEqual(StockMovement.objects.count(), 0)
                obj.is_active = True
                obj.save()


class PriceTests(CartTestCase):
    def test_unit_price_for(self):
        self.soda.price = D('10.05')
        own = self.make_presentation(self.soda, name='Reja', factor=D('12'), price=D('99.99'))
        cases = [
            (None, 'pos', D('10.05')),
            (None, 'wholesale', D('9.05')),          # 9.045 sube
            (self.box, 'pos', D('241.20')),
            (self.box, 'wholesale', D('217.08')),    # descuento sobre factor x precio
            (own, 'pos', D('99.99')),
            (own, 'wholesale', D('99.99')),          # sin descuento adicional
        ]
        for presentation, sale_type, expected in cases:
            with self.subTest(presentation=presentation, sale_type=sale_type):
                self.assertEqual(unit_price_for(self.soda, presentation, sale_type), expected)

    def test_free_presentation_is_not_charged_at_product_price(self):
        gift = self.make_presentation(self.soda, name='Regalo', factor=D('1'), price=D('0'))
        line = self.add_ok(self.soda, presentation_id=gift.id)['cart']['items'][0]
        self.assertEqual((line['unit_price'], line['total']), (0.0, 0.0))

    def test_price_too_large_for_a_line_is_rejected(self):
        self.soda.price = D('99999999.99')
        self.soda.save()
        response = self.add(self.soda, presentation_id=self.box.id)
        self.assertEqual(response.status_code, 400)

    def test_cart_total_too_large_is_rejected(self):
        first = self.make_product('Caro', D('99999999.99'), '1000')
        second = self.make_product('Caro 2', D('99999999.99'), '1000')
        self.add_ok(first, quantity=60)
        response = self.add(second, quantity=60)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(SaleItem.objects.count(), 1)


class BuildLineTests(CartTestCase):
    def test_base_quantity_and_copy_of_what_is_sold(self):
        line = build_line(self.soda, presentation=self.box, quantity=2)
        self.assertEqual(
            (line.quantity, line.unit_label, line.unit_factor, line.unit_price, line.base_quantity),
            (D('2'), 'Caja 24', D('24'), D('240.00'), D('48.000')),
        )

    def test_rejects_ambiguous_or_inactive(self):
        with self.assertRaises(QuantityError):
            build_line(self.ham, quantity=1, amount=25)
        self.ham.is_active = False
        with self.assertRaises(QuantityError):
            build_line(self.ham)

    def test_resolve_code(self):
        self.assertEqual(resolve_code(self.org, 'box-24'), (self.soda, self.box))
        self.assertEqual(resolve_code(self.org, 'soda-1'), (self.soda, None))
        self.assertEqual(resolve_code(self.org, self.soda.sku.lower()), (self.soda, None))
        for code in ('', '   ', 'nada', 'x' * 300, 'a\x00b', None, 5):
            self.assertIsNone(resolve_code(self.org, code))
        self.box.is_active = False
        self.box.save()
        self.assertIsNone(resolve_code(self.org, 'BOX-24'))

    def test_lock_stock(self):
        with transaction.atomic():
            stocks = lock_stock(self.org, self.branch, {self.soda: D('100')})
            self.assertEqual(stocks[self.soda].quantity, D('100'))
            with self.assertRaises(StockError) as caught:
                lock_stock(self.org, self.branch, {self.soda: D('100.001')})
        self.assertEqual(caught.exception.available, D('100'))


class ScanAndCacheTests(CartTestCase):
    def test_scan_presentation_barcode(self):
        product = self.post('api_scan_product', {'barcode': 'box-24'}).json()['product']
        self.assertEqual((product['id'], product['presentation_id']), (self.soda.id, self.box.id))

    def test_scan_product_code_has_no_presentation(self):
        product = self.post('api_scan_product', {'barcode': 'SODA-1'}).json()['product']
        self.assertIsNone(product['presentation_id'])

    def test_products_cache_includes_units_and_presentations(self):
        self.make_presentation(self.soda, name='Baja', factor=D('2'), is_active=False)
        products = self.client.get(reverse('sales:api_products_cache')).json()['products']
        by_id = {p['id']: p for p in products}
        soda = by_id[self.soda.id]
        self.assertEqual((soda['base_unit'], soda['allows_decimals']), ('pza', False))
        self.assertEqual(soda['wholesale_price'], 9.0)
        self.assertEqual(soda['presentations'], [{
            'id': self.box.id, 'name': 'Caja 24', 'factor': 24.0, 'barcode': 'BOX-24',
            'price': 240.0, 'wholesale_price': 216.0,
        }])
        self.assertTrue(by_id[self.ham.id]['allows_decimals'])

    def test_cart_line_fields(self):
        line = self.add_ok(self.ham, quantity='0,250')['cart']['items'][0]
        self.assertEqual(set(line), {
            'id', 'product_id', 'presentation_id', 'product_name', 'quantity', 'unit_label',
            'allows_decimals', 'unit_price', 'subtotal', 'tax_amount', 'total', 'requested_amount',
        })
        self.assertEqual((line['quantity'], line['unit_label']), (0.25, 'kg'))
        self.assertTrue(line['allows_decimals'])


class InvalidInputTests(CartTestCase):
    def assertRejected(self, response, *statuses):
        self.assertIn(response.status_code, statuses or (400,), response.content)
        self.assertTrue(response.json()['error'])

    def test_invalid_quantity_returns_400(self):
        cases = [
            (self.ham, 'abc'), (self.soda, '0.5'), (self.soda, ''), (self.soda, 0),
            (self.soda, -1), (self.soda, 'NaN'), (self.soda, 'Infinity'), (self.soda, 1e300),
            (self.soda, True), (self.soda, []), (self.soda, {}),
        ]
        for product, quantity in cases:
            with self.subTest(quantity=quantity):
                self.assertRejected(self.add(product, quantity=quantity))
        self.assertEqual(Sale.objects.count(), 0)
        self.assertNotIn('current_sale', self.client.session)

    def test_invalid_add_fields(self):
        base = {'product_id': self.ham.id}
        cases = [
            {}, {'product_id': 'abc'}, {'product_id': [1]}, {'product_id': True},
            {'product_id': 10 ** 30}, {'product_id': '²'},
            {**base, 'presentation_id': 'x'}, {**base, 'capture_unit': 'ml'},
            {**base, 'capture_unit': 5}, {**base, 'capture_unit': ['g']},
            {**base, 'amount': 'abc'}, {**base, 'amount': True}, {**base, 'amount': []},
            {**base, 'amount': -5}, {**base, 'amount': 'NaN'}, {**base, 'amount': '1e999999'},
            {**base, 'amount': 25, 'quantity': 1}, {**base, 'sale_type': []},
            {**base, 'sale_type': 'otro'},
        ]
        for payload in cases:
            with self.subTest(payload=payload):
                self.assertRejected(self.post('api_add_to_cart', payload))
        self.assertEqual(Sale.objects.count(), 0)

    def test_empty_capture_unit_means_base_unit(self):
        line = self.add_ok(self.ham, quantity=2, capture_unit='')['cart']['items'][0]
        self.assertEqual(line['quantity'], 2)

    def test_unknown_product_is_404(self):
        self.assertRejected(self.post('api_add_to_cart', {'product_id': 999999}), 404)

    def test_bad_bodies(self):
        names = [
            'api_add_to_cart', 'api_update_item_quantity', 'api_remove_from_cart',
            'api_checkout', 'api_scan_product', 'api_switch_branch', 'api_sync_offline',
        ]
        bodies = ['', '{', '[]', '1', 'null', b'\xff\xfe\x00', '[' * 100000, '9' * 10000]
        for name in names:
            for body in bodies:
                with self.subTest(name=name, body=body[:10]):
                    self.assertRejected(self.post(name, body))

    def test_other_endpoints_reject_wrong_types(self):
        cases = [
            ('api_scan_product', {'barcode': 5}),
            ('api_scan_product', {}),
            ('api_switch_branch', {'branch_id': 'abc'}),
            ('api_remove_from_cart', {}),
            ('api_remove_from_cart', {'item_id': 'abc'}),
            ('api_sync_offline', {'sales': 5}),
            ('api_sync_offline', {'sales': [5]}),
        ]
        for name, payload in cases:
            with self.subTest(name=name, payload=payload):
                self.assertRejected(self.post(name, payload))

    def test_invalid_update_fields(self):
        item_id = self.add_ok(self.soda, quantity=2)['item']['id']
        cases = [
            {}, {'item_id': item_id}, {'item_id': 'abc', 'delta': 1},
            {'item_id': item_id, 'delta': 'abc'}, {'item_id': item_id, 'delta': None},
            {'item_id': item_id, 'delta': True}, {'item_id': item_id, 'delta': 'NaN'},
            {'item_id': item_id, 'delta': 1e300}, {'item_id': item_id, 'delta': 0.5},
            {'item_id': item_id, 'quantity': 0}, {'item_id': item_id, 'quantity': 'abc'},
            {'item_id': item_id, 'quantity': '1.5'}, {'item_id': item_id, 'quantity': 3, 'delta': 1},
            {'item_id': item_id, 'quantity': 1, 'capture_unit': 'g'},
        ]
        for payload in cases:
            with self.subTest(payload=payload):
                self.assertRejected(self.post('api_update_item_quantity', payload))
        self.assertEqual(SaleItem.objects.get().quantity, D('2'))

    def test_invalid_checkout_fields(self):
        self.add_ok(self.soda)
        cases = [
            {'amount_paid': 'abc'}, {'amount_paid': 'NaN'}, {'amount_paid': 'Infinity'},
            {'amount_paid': -1}, {'amount_paid': 1e300}, {'amount_paid': []},
            {'amount_paid': True}, {'payment_method': []}, {'payment_method': 'oro'},
            {'sale_type': {}}, {'customer_id': 'abc'}, {'customer_id': 999999},
            {'customer_id': [1]}, {'amount_paid': 1},
        ]
        for payload in cases:
            with self.subTest(payload=payload):
                self.assertRejected(self.checkout(**payload))
        self.assertEqual(Sale.objects.get().status, 'draft')
        self.assertEqual(self.stock_of(self.soda), D('100'))

    def test_numbers_beyond_decimal_context_are_rejected(self):
        item_id = self.add_ok(self.soda)['item']['id']
        for huge in ('1e1000000', '-1e1000000', '1e999999999999999999999'):
            with self.subTest(huge=huge):
                self.assertRejected(self.update(item_id, delta=huge))
                self.assertRejected(self.update(item_id, quantity=huge))
                self.assertRejected(self.add(self.soda, quantity=huge))
                self.assertRejected(self.add(self.ham, amount=huge))
                self.assertRejected(self.checkout(amount_paid=huge))
        sale = {'offline_id': 'h-1', 'amount_paid': '1e1000000', 'change': '-1e1000000',
                'items': [{'product_id': self.soda.id, 'quantity': 1}]}
        result = self.post('api_sync_offline', {'sales': [sale]}).json()['results'][0]
        self.assertTrue(result['success'], result)
        self.assertEqual(Sale.objects.get(pk=result['sale_id']).paid_amount, D('10.00'))

    def test_checkout_accepts_what_the_page_sends(self):
        self.add_ok(self.soda)
        response = self.checkout(
            payment_method='card', amount_paid=10.0, sale_type='pos', customer_id='',
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(SalesPayment.objects.get().method, 'card_debit')


class PastSalesNeverChangeTests(CartTestCase):
    def snapshot(self, sale):
        sale.refresh_from_db()
        return (
            sale.status, sale.total,
            list(sale.items.order_by('id').values_list('id', 'quantity', 'total')),
        )

    def sell(self):
        item_id = self.add_ok(self.soda, quantity=2)['item']['id']
        self.assertEqual(self.checkout().status_code, 200)
        return Sale.objects.get(status='paid'), item_id

    def test_paid_sale_cannot_be_edited(self):
        sale, item_id = self.sell()
        before = self.snapshot(sale)
        session = self.client.session
        for current in (None, sale.id):
            # Sin venta actual, o con una sesión que aún apunta a la venta pagada.
            if current:
                session['current_sale'] = current
                session.save()
            with self.subTest(current=current):
                self.assertEqual(self.update(item_id, delta=1).status_code, 404)
                self.assertEqual(self.update(item_id, quantity=1).status_code, 404)
                self.assertEqual(self.update(item_id, delta=-5).status_code, 404)
                response = self.post('api_remove_from_cart', {'item_id': item_id})
                self.assertEqual(response.status_code, 404)
                self.assertEqual(self.checkout().status_code, 400)
                self.post('api_clear_cart')
                self.assertEqual(self.snapshot(sale), before)
        self.add_ok(self.soda)
        self.assertEqual(self.snapshot(sale), before)
        self.assertEqual(Sale.objects.count(), 2)

    def test_open_cart_cannot_touch_another_sale(self):
        sale, paid_item = self.sell()
        other_draft = Sale.objects.create(
            organization=self.org, branch=self.branch, created_by=self.admin,
        )
        other_item = SaleItem.objects.create(
            organization=self.org, sale=other_draft, product=self.soda, unit_price=D('10'),
        )
        self.add_ok(self.soda)
        for item_id in (paid_item, other_item.id):
            self.assertEqual(self.update(item_id, delta=1).status_code, 404)
            response = self.post('api_remove_from_cart', {'item_id': item_id})
            self.assertEqual(response.status_code, 404)
        other_item.refresh_from_db()
        self.assertEqual(other_item.quantity, D('1'))
        self.assertEqual(SaleItem.objects.filter(sale=sale).get().quantity, D('2'))

    def test_session_pointing_to_another_org_is_ignored(self):
        other_org = Organization.objects.create(
            name='Otra', rfc='XEXX010101000', razon_social='Otra SA',
            regimen_fiscal='601', codigo_postal='01000',
        )
        foreign_sale = Sale.objects.create(organization=other_org)
        foreign_product = Product.objects.create(organization=other_org, name='A', price=D('1'))
        item = SaleItem.objects.create(
            organization=other_org, sale=foreign_sale, product=foreign_product,
        )
        session = self.client.session
        session['current_sale'] = foreign_sale.id
        session.save()
        self.assertEqual(self.update(item.id, delta=1).status_code, 404)
        self.assertEqual(self.checkout().status_code, 400)
        self.post('api_clear_cart')
        self.assertTrue(Sale.objects.filter(pk=foreign_sale.pk).exists())


class UpdateAndRemoveTests(CartTestCase):
    def test_delta_still_works_and_removes_at_zero(self):
        item_id = self.add_ok(self.soda, quantity=2)['item']['id']
        self.assertEqual(self.update(item_id, delta=5).json()['cart']['items'][0]['quantity'], 7)
        cart = self.update(item_id, delta=-7).json()['cart']
        self.assertEqual((cart['items'], cart['total']), ([], 0.0))

    def test_can_reduce_when_stock_dropped(self):
        item_id = self.add_ok(self.soda, quantity=5)['item']['id']
        Stock.objects.filter(product=self.soda).update(quantity=1)
        self.assertEqual(self.update(item_id, delta=-1).status_code, 200)
        self.assertEqual(self.update(item_id, delta=1).status_code, 400)

    def test_update_checks_all_lines_of_the_product(self):
        Stock.objects.filter(product=self.soda).update(quantity=30)
        self.add_ok(self.soda, presentation_id=self.box.id)
        item_id = self.add_ok(self.soda, quantity=6)['item']['id']
        response = self.update(item_id, quantity=7)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['available'], 30)
        self.assertEqual(SaleItem.objects.get(pk=item_id).quantity, D('6'))

    def test_remove(self):
        item_id = self.add_ok(self.soda)['item']['id']
        response = self.post('api_remove_from_cart', {'item_id': item_id})
        self.assertEqual(response.json()['cart']['items'], [])


class OfflineSyncUnitTests(CartTestCase):
    def test_offline_lines_move_base_stock_together(self):
        sale = {'offline_id': 'u-1', 'items': [
            {'product_id': self.ham.id, 'quantity': '0.250'},
            {'product_id': self.ham.id, 'quantity': 4.9},
        ]}
        result = self.post('api_sync_offline', {'sales': [sale]}).json()['results'][0]
        self.assertFalse(result['success'])
        self.assertIn('Stock insuficiente para Jamón', result['error'])
        sale['items'][1]['quantity'] = 1
        result = self.post('api_sync_offline', {'sales': [sale]}).json()['results'][0]
        self.assertTrue(result['success'], result)
        self.assertEqual(self.stock_of(self.ham), D('3.750'))
        self.assertEqual(Sale.objects.get().total, D('225.00'))


class OrderUnitTests(CartTestCase):
    def create_order(self, product, quantity):
        return self.client.post(reverse('logistics:order_create'), {
            'customer': self.customer.pk, 'products': [product.pk], 'quantities': [quantity],
        })

    def fulfill(self, order):
        return self.client.post(reverse('logistics:order_fulfill', args=[order.pk]))

    def test_decimal_order_is_fulfilled_in_base_unit(self):
        self.assertEqual(self.create_order(self.ham, '0,250').status_code, 302)
        order = Order.objects.get()
        self.assertEqual((order.items.get().quantity, order.total), (D('0.250'), D('45.00')))
        self.fulfill(order)
        item = SaleItem.objects.get()
        self.assertEqual((item.base_quantity, item.unit_label), (D('0.250'), 'kg'))
        self.assertEqual(self.stock_of(self.ham), D('4.750'))
        self.cancel(item.sale)
        self.assertEqual(self.stock_of(self.ham), D('5'))

    def test_order_rejects_invalid_quantities(self):
        for product, quantity in (
            (self.soda, '1.5'), (self.soda, 'abc'), (self.soda, 'NaN'), (self.ham, '1e50'),
        ):
            with self.subTest(quantity=quantity):
                self.assertContains(
                    self.create_order(product, quantity), 'Revisa las cantidades del pedido.',
                )
        self.assertEqual(Order.objects.count(), 0)

    def test_services_need_no_stock_and_cancel_adds_none(self):
        service = Product.objects.create(
            organization=self.org, name='Flete', price=D('50'), type='service',
        )
        stock = Stock.objects.create(
            organization=self.org, product=service, branch=self.branch, quantity=0,
        )
        order = Order.objects.create(organization=self.org, customer=self.customer, number='ORD-S')
        OrderItem.objects.create(
            organization=self.org, order=order, product=service, quantity=2, price=D('50'),
        )
        order.calculate_totals()
        self.fulfill(order)
        self.cancel(Sale.objects.get())
        stock.refresh_from_db()
        self.assertEqual(stock.quantity, D('0'))
        self.assertEqual(StockMovement.objects.count(), 0)

    def test_free_order_line_stays_free(self):
        order = Order.objects.create(organization=self.org, customer=self.customer, number='ORD-F')
        OrderItem.objects.create(
            organization=self.org, order=order, product=self.product, quantity=1, price=D('0'),
        )
        order.calculate_totals()
        self.fulfill(order)
        self.assertEqual(Sale.objects.get().total, D('0'))
        self.assertEqual(sum(i.amount for i in Income.objects.all()), D('0'))
