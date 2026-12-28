from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.crm import credit, loyalty
from apps.crm.models import Customer
from apps.inventory.models import Batch, Product, Stock
from apps.users.models import Branch, Membership, Organization, User

from . import register, returns
from .models import CustomerLoyalty, LoyaltyProgram, Sale, SaleItem, SalesPayment


class NuevasFuncionesTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='A', rfc='AAA010101AAA', razon_social='A',
                                               regimen_fiscal='601')
        self.main = Branch.objects.create(organization=self.org, name='Centro', is_main=True)
        self.other = Branch.objects.create(organization=self.org, name='Norte')
        self.admin = User.objects.create_user('jefa', password='x')
        Membership.objects.create(user=self.admin, organization=self.org, role='admin_central',
                                  branch=self.main)
        self.client.force_login(self.admin)
        self.product = Product.objects.create(organization=self.org, name='Jabón', price=Decimal('10'),
                                              tax_rate=Decimal('16'))
        self.stock = Stock.objects.create(organization=self.org, product=self.product, branch=self.main,
                                          quantity=Decimal('20'))
        self.customer = Customer.objects.create(organization=self.org, name='Ana')

    def _quantity(self, branch):
        return Stock.objects.get(product=self.product, branch=branch).quantity

    def _sale(self, credit_amount='0'):
        sale = Sale.objects.create(organization=self.org, branch=self.main, created_by=self.admin,
                                   customer=self.customer, status='draft')
        item = SaleItem.objects.create(organization=self.org, sale=sale, product=self.product,
                                       quantity=Decimal('4'), unit_price=Decimal('10'))
        sale.calculate_total()
        sale.credit_amount = Decimal(credit_amount)
        SalesPayment.objects.create(organization=self.org, sale=sale,
                                    amount=sale.total - sale.credit_amount, method='cash')
        sale.status = 'paid'
        sale.save()
        if sale.credit_amount:
            credit.charge(sale, self.admin)
        Stock.objects.filter(pk=self.stock.pk).update(quantity=Decimal('16'))
        return sale, item

    def _cash(self):
        return sum(move.amount for move in register.pending(self.org, self.main))

    def test_devolucion_parcial_regresa_stock_y_dinero_y_luego_cancelar_no_duplica(self):
        sale, item = self._sale()
        refund = returns.give_back(sale, {item.pk: '1'}, method='cash', reason='x', user=self.admin)
        self.assertEqual(refund.amount, Decimal('10.00'))
        self.assertEqual(self._quantity(self.main), Decimal('17'))
        self.assertEqual(self._cash(), Decimal('30.00'))
        with self.assertRaises(returns.ReturnError):
            returns.give_back(sale, {item.pk: '4'}, method='cash', reason='x', user=self.admin)
        self.client.post(reverse('sales:sale_cancel', args=[sale.pk]))
        self.assertEqual(self._quantity(self.main), Decimal('20'))
        self.assertEqual(self._cash(), Decimal('0.00'))
        self.assertEqual(sum(i.amount for i in sale.incomes.all()), Decimal('0.00'))

    def test_devolucion_de_venta_fiada_baja_la_deuda(self):
        sale, item = self._sale(credit_amount='30')
        returns.give_back(sale, {item.pk: '2'}, method='cash', reason='x', user=self.admin)
        self.assertEqual(credit.balance(self.customer), Decimal('10.00'))
        self.assertEqual(self._cash(), Decimal('10.00'))
        self.client.post(reverse('sales:sale_cancel', args=[sale.pk]))
        self.assertEqual(credit.balance(self.customer), Decimal('0.00'))
        self.assertEqual(self._cash(), Decimal('0.00'))

    def test_puntos_se_ganan_se_quitan_y_se_canjean(self):
        LoyaltyProgram.objects.create(organization=self.org, name='P', points_per_peso=Decimal('0.10'))
        sale, item = self._sale()
        points = lambda: CustomerLoyalty.objects.get(customer=self.customer).points_balance
        self.assertEqual(points(), 4)
        returns.give_back(sale, {item.pk: '2'}, method='cash', reason='x', user=self.admin)
        self.assertEqual(points(), 2)
        self.assertFalse(loyalty.redeem(self.customer, 3))
        self.assertTrue(loyalty.redeem(self.customer, 2))
        self.assertEqual(points(), 0)
        self.assertEqual(self.client.get(reverse('crm:points')).status_code, 200)

    def test_la_pantalla_de_venta_devuelve(self):
        sale, item = self._sale()
        self.assertContains(self.client.get(reverse('sales:sale_detail', args=[sale.pk])), 'Devolver parte')
        self.client.post(reverse('sales:sale_return', args=[sale.pk]),
                         {f'qty_{item.pk}': '1', 'method': 'cash', 'reason': 'roto'})
        self.assertEqual(sale.refunds.count(), 1)
        response = self.client.get(reverse('finance:invoice_from_sale', args=[sale.pk]))
        self.assertRedirects(response, reverse('sales:sale_detail', args=[sale.pk]),
                             fetch_redirect_response=False)
        self.assertFalse(sale.invoices.exists())

    def test_traspaso(self):
        url = reverse('inventory:transfer')
        data = {'origin': self.main.pk, 'target': self.other.pk, 'product': self.product.pk, 'quantity': '5'}
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual((self._quantity(self.main), self._quantity(self.other)), (Decimal('15'), Decimal('5')))
        self.assertContains(self.client.post(url, {**data, 'quantity': '99'}), 'Stock insuficiente')
        self.assertEqual(self._quantity(self.other), Decimal('5'))

    def test_promocion_cambia_el_precio_de_la_caja_hasta_su_fecha(self):
        today = timezone.localdate()
        self.client.post(reverse('inventory:promotions'),
                         {'product': self.product.pk, 'percent': '25', 'until': today.isoformat()})
        self.product.refresh_from_db()
        self.assertEqual(self.product.sale_price, Decimal('7.50'))
        cache = self.client.get(reverse('sales:api_products_cache')).json()
        self.assertEqual(cache['products'][0]['price'], 7.5)
        response = self.client.post(reverse('sales:api_add_to_cart'),
                                    {'product_id': self.product.pk, 'quantity': 2},
                                    content_type='application/json')
        self.assertEqual(response.json()['cart']['total'], 15.0)
        self.assertContains(self.client.get(reverse('sales:quote')), '15.00')
        self.product.promo_until = today - timedelta(days=1)
        self.assertEqual(self.product.sale_price, Decimal('10'))

    def test_caducidades(self):
        url = reverse('inventory:expiry')
        self.client.post(url, {'product': self.product.pk, 'quantity': '3',
                               'expiry_date': timezone.localdate().isoformat()})
        self.assertContains(self.client.get(url), 'Pronto')
        self.client.post(reverse('inventory:expiry_remove', args=[Batch.objects.get().pk]))
        self.assertFalse(Batch.objects.exists())
