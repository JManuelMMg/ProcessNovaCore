"""Corte de caja y fiado: las cuentas de dinero de punta a punta."""
import json
from decimal import Decimal

from django.urls import reverse

from apps.crm import credit
from apps.crm.models import CreditEntry, Customer
from apps.finance.models import Income
from apps.users.testing import TenantTestCase

from .models import CashCut, CashMove, Sale


class MoneyCase(TenantTestCase):
    def post_json(self, name, data):
        return self.client.post(reverse(name), json.dumps(data), content_type='application/json')

    def sell(self, **payment):
        self.post_json('sales:api_add_to_cart', {'product_id': self.product.pk, 'quantity': 1})
        return self.post_json('sales:api_checkout', payment)

    def fiar(self, paid=0, **extra):
        return self.sell(payment_method='fiado', amount_paid=paid, customer_id=self.customer.pk, **extra)

    def pay(self, amount, method='cash'):
        return self.client.post(reverse('crm:customer_payment', args=[self.customer.pk]),
                                {'amount': amount, 'method': method})

    def close(self, counted, opening='0', left='0'):
        return self.client.post(reverse('sales:cash_close'),
                                {'opening': opening, 'counted': counted, 'left': left})

    def income(self):
        return sum((row.amount for row in Income.objects.filter(organization=self.org)), Decimal('0'))


class CashTests(MoneyCase):
    def test_cash_counts_what_stays_in_the_drawer_not_what_was_handed_over(self):
        self.sell(payment_method='cash', amount_paid=500)
        self.sell(payment_method='card_debit')
        self.client.post(reverse('sales:cash_move'), {'kind': 'out', 'amount': '30', 'note': 'Hielo'})
        self.close('270', opening='200', left='100')
        cut = CashCut.objects.get()
        self.assertEqual((cut.expected, cut.difference, cut.left), (Decimal('270'), Decimal('0'), Decimal('100')))
        self.assertFalse(CashMove.objects.filter(cut=None).exists())

    def test_a_cut_never_counts_the_same_money_twice(self):
        self.sell(payment_method='cash')
        self.close('100')
        self.close('0')
        first, second = CashCut.objects.order_by('pk')
        self.assertEqual((first.expected, second.expected), (Decimal('100'), Decimal('0')))

    def test_cancelling_after_the_cut_takes_the_money_out_of_the_next_one(self):
        self.sell(payment_method='cash')
        self.close('100', left='100')
        self.client.post(reverse('sales:sale_cancel', args=[Sale.objects.get(status='paid').pk]))
        self.close('0', opening='100')
        self.assertEqual(CashCut.objects.order_by('pk').last().difference, Decimal('0'))

    def test_unreadable_or_impossible_amounts_do_not_close(self):
        self.close('abc')
        self.close('10', left='20')
        self.assertFalse(CashCut.objects.exists())

    def test_cashier_does_not_see_the_expected_amount_before_counting(self):
        self.client.force_login(self.make_user('caja', 'employee'))
        self.sell(payment_method='cash')
        self.assertNotContains(self.client.get(reverse('sales:cash')), 'Efectivo que debe haber')
        response = self.close('100')
        self.assertContains(self.client.get(response.url), 'La caja cuadra')


class CreditTests(MoneyCase):
    def test_credit_sale_only_records_what_was_received(self):
        response = self.fiar(paid=30)
        self.assertEqual(response.json()['credit'], 70.0)
        sale = Sale.objects.get(status='paid')
        self.assertEqual((sale.paid_amount, sale.credit_amount, sale.change_amount),
                         (Decimal('30'), Decimal('70'), Decimal('0')))
        self.assertEqual(credit.balance(self.customer), Decimal('70'))
        self.assertEqual(self.income(), Decimal('30'))
        self.assertEqual(CashMove.objects.get().amount, Decimal('30'))
        self.assertContains(self.client.get(reverse('sales:ticket', args=[sale.pk])), 'Queda a deber')

    def test_full_credit_moves_no_money(self):
        self.assertTrue(self.fiar().json()['success'])
        self.assertEqual(self.income(), Decimal('0'))
        self.assertFalse(CashMove.objects.exists())

    def test_credit_needs_a_customer_and_less_than_the_total(self):
        self.assertEqual(self.sell(payment_method='fiado').status_code, 400)
        self.assertEqual(self.fiar(paid=200).status_code, 400)  # El carrito ya suma 200.
        self.assertFalse(Sale.objects.filter(status='paid').exists())

    def test_limit_stops_the_sale_and_keeps_stock(self):
        Customer.objects.filter(pk=self.customer.pk).update(credit_limit=50)
        response = self.fiar()
        self.assertEqual(response.status_code, 400)
        self.assertIn('solo se le puede fiar', response.json()['error'])
        self.assertEqual(self.stock_quantity(), Decimal('10'))
        self.assertFalse(CreditEntry.objects.exists())

    def test_payment_lowers_the_debt_and_enters_the_drawer(self):
        self.fiar()
        self.pay('40')
        self.assertEqual(credit.balance(self.customer), Decimal('60'))
        self.assertEqual(self.income(), Decimal('40'))
        self.pay('100')  # Más de lo que debe: no se anota.
        self.pay('-5')
        self.assertEqual(credit.balance(self.customer), Decimal('60'))

    def test_cancelling_a_credit_sale_removes_the_debt(self):
        self.fiar(paid=30)
        self.client.post(reverse('sales:sale_cancel', args=[Sale.objects.get(status='paid').pk]))
        self.assertEqual(credit.balance(self.customer), Decimal('0'))
        self.assertEqual(self.income(), Decimal('0'))
        self.assertEqual(sum(m.amount for m in CashMove.objects.all()), Decimal('0'))

    def test_customer_with_debt_is_not_deleted(self):
        self.fiar()
        self.client.post(reverse('crm:customer_delete', args=[self.customer.pk]))
        self.assertTrue(Customer.objects.filter(pk=self.customer.pk).exists())

    def test_screens_show_the_debt(self):
        self.fiar()
        self.assertContains(self.client.get(reverse('crm:debt_list')), 'Te deben $100.00')
        self.assertContains(self.client.get(reverse('crm:customer_detail', args=[self.customer.pk])), 'Anotar abono')

    def test_cashier_cannot_change_the_limit(self):
        self.client.force_login(self.make_user('caja', 'employee'))
        self.client.post(reverse('crm:customer_edit', args=[self.customer.pk]),
                         {'name': 'Cliente', 'credit_limit': '999999'})
        self.customer.refresh_from_db()
        self.assertIsNone(self.customer.credit_limit)
