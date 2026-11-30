import json
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse

from apps.finance.models import Income
from apps.inventory.models import Product, Stock
from apps.sales.models import Sale, SaleItem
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
