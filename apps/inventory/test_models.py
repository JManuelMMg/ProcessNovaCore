import json
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse

from apps.ai_engine import services as ai
from apps.logistics.models import Order, OrderItem
from apps.sales.models import SaleItem
from apps.users.testing import TenantTestCase

from .models import Batch, PriceChange, ProductPresentation, StockMovement
from .units import UNITS

D = Decimal


class DecimalModelTests(TenantTestCase):
    def test_stock_accepts_fraction(self):
        self.stock.quantity = D('0.139')
        self.stock.save()
        self.stock.refresh_from_db()
        self.assertEqual(self.stock.quantity, D('0.139'))
        self.assertEqual(self.stock.available_quantity, D('0.139'))

    def test_movement_batch_and_order_item_accept_fraction(self):
        movement = StockMovement.objects.create(
            organization=self.org, product=self.product, stock=self.stock, type='out',
            quantity=D('0.139'), quantity_before=D('1.500'), quantity_after=D('1.361'),
        )
        batch = Batch.objects.create(
            organization=self.org, product=self.product, stock=self.stock,
            batch_number='L1', quantity=D('2.250'),
        )
        order = Order.objects.create(organization=self.org, customer=self.customer, number='ORD-D')
        item = OrderItem.objects.create(
            organization=self.org, order=order, product=self.product,
            quantity=D('0.500'), price=D('100'),
        )
        for obj in (movement, batch, item):
            obj.refresh_from_db()
        self.assertEqual(
            (movement.quantity, movement.quantity_before, movement.quantity_after),
            (D('0.139'), D('1.500'), D('1.361')),
        )
        self.assertEqual(batch.quantity, D('2.250'))
        self.assertEqual(item.quantity, D('0.500'))

    def make_line(self, **fields):
        sale = self.paid_sale()
        return SaleItem.objects.create(
            organization=self.org, sale=sale, product=self.product, **fields,
        )

    def test_sale_item_base_quantity(self):
        box = ProductPresentation.objects.create(
            organization=self.org, product=self.product, name='Caja 24', factor=D('24'),
        )
        item = self.make_line(quantity=2, presentation=box, unit_factor=box.factor)
        item.refresh_from_db()
        self.assertEqual(str(item.base_quantity), '48.000')
        self.assertEqual(item.unit_label, 'Caja 24')
        self.assertIsNone(item.requested_amount)

    def test_sale_item_defaults_to_base_unit(self):
        item = self.make_line(quantity=3)
        item.refresh_from_db()
        self.assertEqual(item.unit_factor, D('1'))
        self.assertEqual(item.base_quantity, D('3'))
        self.assertEqual(item.unit_label, 'pza')

    def test_sale_item_keeps_label_and_rounds_half_up(self):
        item = self.make_line(quantity=D('0.005'), unit_factor=D('0.500'), unit_label='Copia')
        item.refresh_from_db()
        self.assertEqual(item.base_quantity, D('0.003'))
        self.assertEqual(item.unit_label, 'Copia')

    def test_product_unit(self):
        self.assertEqual(self.product.base_unit, 'pza')
        self.assertIs(self.product.unit, UNITS['pza'])
        self.product.base_unit = 'kg'
        self.assertIs(self.product.unit, UNITS['kg'])

    def test_presentation_factor_must_be_positive(self):
        for factor in (D('0'), D('-1')):
            presentation = ProductPresentation(
                organization=self.org, product=self.product, name='Mala', factor=factor,
            )
            with self.assertRaises(ValidationError):
                presentation.full_clean()
            with self.assertRaises(IntegrityError), transaction.atomic():
                presentation.save()

    def test_price_change_is_one_per_product(self):
        fields = dict(
            organization=self.org, product=self.product,
            old_price=D('100'), new_price=D('116'), tax_rate=D('16'),
        )
        PriceChange.objects.create(**fields)
        with self.assertRaises(IntegrityError), transaction.atomic():
            PriceChange.objects.create(**fields)


class QuantityOutputTests(TenantTestCase):
    """Django serializa Decimal como texto: las cantidades deben salir como números."""

    def post(self, name, payload):
        return self.client.post(
            reverse(name), data=json.dumps(payload), content_type='application/json',
        )

    def assertNumber(self, value, expected):
        self.assertIsInstance(value, (int, float))
        self.assertEqual(value, expected)

    def add_to_cart(self, quantity=1):
        return self.post('sales:api_add_to_cart', {'product_id': self.product.id, 'quantity': quantity})

    def test_cart_json_quantities_are_numbers(self):
        self.add_to_cart(1)
        payload = self.add_to_cart(2).json()
        self.assertNumber(payload['item']['quantity'], 3)
        self.assertNumber(payload['cart']['items'][0]['quantity'], 3)
        cart = self.client.get(reverse('sales:api_get_cart')).json()
        self.assertNumber(cart['items'][0]['quantity'], 3)
        updated = self.post('sales:api_update_item_quantity', {
            'item_id': cart['items'][0]['id'], 'delta': 1,
        }).json()
        self.assertNumber(updated['cart']['items'][0]['quantity'], 4)

    def test_insufficient_stock_reports_number_without_extra_zeros(self):
        too_many = self.add_to_cart(11)
        item_id = self.add_to_cart(10).json()['item']['id']
        merged = self.add_to_cart(1)
        updated = self.post('sales:api_update_item_quantity', {'item_id': item_id, 'delta': 1})
        for response in (too_many, merged, updated):
            self.assertEqual(response.status_code, 400)
            self.assertNumber(response.json()['available'], 10)
            self.assertEqual(response.json()['error'], 'Stock insuficiente. Disponible: 10')

        self.stock.quantity = D('0.500')
        self.stock.save()
        checkout = self.post('sales:api_checkout', {})
        self.assertEqual(
            checkout.json()['error'], 'Stock insuficiente para Producto. Disponible: 0.5',
        )

    def test_products_cache_stock_is_number(self):
        products = self.client.get(reverse('sales:api_products_cache')).json()['products']
        self.assertNumber(products[0]['stock'], 10)

    def test_scan_stock_is_number(self):
        self.product.barcode = '123'
        self.product.save()
        product = self.post('sales:api_scan_product', {'barcode': '123'}).json()['product']
        self.assertNumber(product['stock'], 10)

    def test_inventory_json_quantities_are_numbers(self):
        added = self.post('inventory:api_add_stock', {'product_id': self.product.id, 'quantity': 5})
        self.assertNumber(added.json()['new_quantity'], 15)
        self.stock.refresh_from_db()
        self.stock.min_quantity = D('20.500')
        self.stock.save()
        row = self.client.get(reverse('inventory:api_low_stock')).json()['low_stock'][0]
        self.assertNumber(row['stock_quantity'], 15)
        self.assertNumber(row['min_quantity'], 20.5)

    def test_sales_stats_quantity_is_number(self):
        self.paid_sale()
        stats = self.client.get(reverse('sales:api_sales_stats')).json()
        self.assertNumber(stats['top_products'][0]['total_quantity'], 1)

    def test_stock_alert_message_has_no_extra_zeros(self):
        self.stock.quantity = D('1')
        self.stock.save()
        message = self.org.notification_set.filter(type='stock_alert').first().message
        self.assertIn('tiene 1 unidades, mínimo recomendado 1', message)


class AiQuantityTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        self.product.base_unit = 'kg'
        self.product.cost = D('10')
        self.product.save()
        sale = self.paid_sale()
        item = sale.items.get()
        item.quantity = D('2.500')
        item.save()
        self.stock.quantity = D('0.250')
        self.stock.min_quantity = D('1.500')
        self.stock.save()

    def assertNumbers(self, data, **expected):
        for key, value in expected.items():
            self.assertIsInstance(data[key], (int, float), key)
            self.assertEqual(data[key], value, key)

    def test_purchase_suggestions_keep_decimals(self):
        suggestion = ai.analizar_inventario_y_sugerir_compras(self.org)['sugerencias_compras'][0]
        self.assertNumbers(
            suggestion, stock_actual=0.25, stock_minimo=1.5, demanda_mensual=2.5,
            nivel_reorden=3.75, cantidad_sugerida=3.5, costo_total=35.0,
        )

    def test_piece_reorder_level_stays_whole(self):
        self.product.base_unit = 'pza'
        self.product.save()
        item = SaleItem.objects.get()
        item.quantity = 3
        item.save()
        suggestion = ai.analizar_inventario_y_sugerir_compras(self.org)['sugerencias_compras'][0]
        self.assertNumbers(suggestion, nivel_reorden=4)

    def test_low_stock_sales_and_report_quantities(self):
        low = ai.obtener_productos_bajo_stock(self.org)['productos_bajo_stock'][0]
        self.assertNumbers(low, stock_actual=0.25, stock_minimo=1.5, diferencia=1.25)
        recent = ai.obtener_ventas_recientes(self.org)['ventas'][0]['items'][0]
        self.assertNumbers(recent, cantidad=2.5)
        top = ai.generar_reporte_ventas(self.org)['productos_top'][0]
        self.assertNumbers(top, total_cantidad=2.5)


class AiPriceTests(TenantTestCase):
    def recommend(self, **fields):
        for name, value in fields.items():
            setattr(self.product, name, value)
        self.product.save()
        return ai.recomendar_precios(self.org)['recomendaciones'][0]

    def test_prices_are_compared_without_tax_and_suggested_with_tax(self):
        row = self.recommend(price=D('116'), cost=D('50'))
        # Sin ventas la demanda es baja: 50 x 1.5 x 0.9 = 67.50 sin IVA.
        self.assertEqual(row['precio_actual'], 116.0)
        self.assertEqual(row['precio_actual_sin_iva'], 100.0)
        self.assertEqual(row['margen_actual'], 50.0)
        self.assertEqual(row['precio_sugerido'], 78.3)
        self.assertEqual(row['precio_minimo'], 69.6)
        self.assertEqual(row['margen_sugerido'], 25.93)

    def test_price_that_only_covers_cost_with_tax_is_flagged(self):
        row = self.recommend(price=D('110'), cost=D('100'))
        self.assertLess(row['margen_actual'], 0)
        self.assertIn('debajo del costo', row['justificacion'])

    def test_exempt_product_gets_no_tax(self):
        row = self.recommend(price=D('100'), cost=D('50'), is_taxable=False)
        self.assertEqual((row['precio_actual_sin_iva'], row['precio_sugerido']), (100.0, 67.5))
