from decimal import Decimal

from django.core.exceptions import ValidationError
from django.urls import reverse

from apps.finance.models import Income
from apps.sales.models import Sale
from apps.users.testing import TenantTestCase

from .models import Order, OrderItem


class OrderTests(TenantTestCase):
    def make_order(self, *quantities):
        order = Order.objects.create(organization=self.org, customer=self.customer, number='ORD-T')
        for quantity in quantities:
            OrderItem.objects.create(
                organization=self.org, order=order, product=self.product,
                quantity=quantity, price=Decimal('100'), tax_rate=Decimal('16'),
            )
        order.calculate_totals()
        return order

    def fulfill(self, order):
        return self.client.post(reverse('logistics:order_fulfill', args=[order.pk]))

    def test_create_order_from_form(self):
        response = self.client.post(reverse('logistics:order_create'), {
            'customer': self.customer.pk, 'products': [self.product.pk], 'quantities': ['2'],
        })
        self.assertEqual(response.status_code, 302)
        order = Order.objects.get()
        self.assertEqual(
            (order.subtotal, order.tax, order.total),
            (Decimal('172.41'), Decimal('27.59'), Decimal('200.00')),
        )

    def test_fulfill_records_income_and_moves_stock(self):
        order = self.make_order(2)
        self.fulfill(order)
        self.assertEqual([i.amount for i in Income.objects.all()], [Decimal('200.00')])
        self.assertEqual(self.stock_quantity(), 8)

    def test_fulfill_twice_creates_one_sale(self):
        order = self.make_order(2)
        self.fulfill(order)
        self.fulfill(order)
        self.assertEqual(Sale.objects.count(), 1)
        self.assertEqual(self.stock_quantity(), 8)

    def test_fulfill_without_enough_stock_changes_nothing(self):
        order = self.make_order(6, 6)
        self.fulfill(order)
        order.refresh_from_db()
        self.assertEqual(order.status, 'pending')
        self.assertEqual(Sale.objects.count(), 0)
        self.assertEqual(self.stock_quantity(), 10)

    def test_order_for_exempt_product_is_not_taxed(self):
        self.product.is_taxable = False
        self.product.save()
        self.client.post(reverse('logistics:order_create'), {
            'customer': self.customer.pk, 'products': [self.product.pk], 'quantities': ['2'],
        })
        order = Order.objects.get()
        self.assertEqual((order.tax, order.total), (Decimal('0'), Decimal('200')))

    def test_new_order_is_fulfilled_with_inclusive_prices(self):
        self.fulfill(self.make_order(2))
        sale = Sale.objects.get()
        self.assertTrue(sale.items.get().price_includes_tax)
        self.assertEqual(sale.total, Decimal('200.00'))

    def test_fulfilling_legacy_order_keeps_total(self):
        order = Order.objects.create(organization=self.org, customer=self.customer, number='ORD-L')
        OrderItem.objects.create(
            organization=self.org, order=order, product=self.product, quantity=1,
            price=Decimal('100'), tax_rate=Decimal('16'), price_includes_tax=False,
        )
        order.calculate_totals()
        self.assertEqual(order.total, Decimal('116.00'))
        self.fulfill(order)
        sale = Sale.objects.get()
        self.assertFalse(sale.items.get().price_includes_tax)
        self.assertEqual(sale.total, Decimal('116.00'))
        self.assertEqual([i.amount for i in Income.objects.all()], [Decimal('116.00')])

    def test_discount_larger_than_amount_is_a_validation_error(self):
        item = self.make_order(1).items.get()
        item.discount = Decimal('101')
        with self.assertRaises(ValidationError):
            item.full_clean()

    def test_create_order_rejects_negative_quantity(self):
        response = self.client.post(reverse('logistics:order_create'), {
            'customer': self.customer.pk, 'products': [self.product.pk], 'quantities': ['-1'],
        })
        self.assertContains(response, 'Revisa las cantidades del pedido.')
        self.assertEqual(Order.objects.count(), 0)

    def test_order_list_feeds_the_charts_and_board(self):
        self.make_order(2)
        context = self.client.get(reverse('logistics:order_list')).context
        self.assertEqual([row['value'] for row in context['by_stage']], [1, 0, 0, 0, 0])
        self.assertEqual(len(context['by_day']), 14)
        self.assertEqual(context['by_day'][-1]['value'], 1)
        self.assertEqual(len(context['board'][0]['orders']), 1)
