from decimal import Decimal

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
        self.assertEqual(Order.objects.get().total, Decimal('232.00'))

    def test_fulfill_records_income_and_moves_stock(self):
        order = self.make_order(2)
        self.fulfill(order)
        self.assertEqual([i.amount for i in Income.objects.all()], [Decimal('232.00')])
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
