"""Tablero de Finanzas: los hechos que alimentan las gráficas, el resumen y el detalle."""
from datetime import timedelta
from decimal import Decimal

from django.test import RequestFactory

from apps.sales.models import Sale, SalesPayment

from . import board
from .models import Expense
from .scope import Period
from .test_screens import MoneyCase

D = Decimal


class BoardCase(MoneyCase):
    def period(self, query='', user=None):
        request = RequestFactory().get('/' + query)
        request.user = user or self.admin
        request.organization = self.org
        return Period.from_request(request)

    def facts(self, query='', user=None):
        return board.facts(self.period(query, user))

    def month_start(self, months_ago):
        month = self.today.replace(day=1)
        for _ in range(months_ago):
            month = (month - timedelta(days=1)).replace(day=1)
        return month

    def pay(self, sale, method, amount):
        return SalesPayment.objects.create(
            organization=self.org, sale=sale, method=method, amount=D(amount))


class FactsTests(BoardCase):
    def test_expenses_are_grouped_in_integer_cents(self):
        self.expense('30.50')
        self.expense('10')
        rows = [row for row in self.facts() if row['k'] == 'e']
        self.assertEqual(rows, [{
            'd': self.today.isoformat(), 'k': 'e', 'c': 'rent',
            'b': self.branch.pk, 'a': 4050, 'm': [],
        }])

    def test_window_is_six_months_ending_at_the_chosen_month(self):
        self.expense('1', date=self.month_start(5))
        self.expense('2', date=self.month_start(6))
        days = {row['d'] for row in self.facts()}
        self.assertIn(self.month_start(5).isoformat(), days)
        self.assertNotIn(self.month_start(6).isoformat(), days)

        self.expense('3')  # este mes: queda después del mes elegido
        chosen = self.month_start(1)
        days = {row['d'] for row in self.facts(f'?mes={chosen:%Y-%m}')}
        self.assertNotIn(self.today.isoformat(), days)
        self.assertIn(self.month_start(6).isoformat(), days)

    def test_cancelled_movements_are_left_out(self):
        from django.utils import timezone
        self.expense('30')
        self.expense('40', cancelled_at=timezone.now())
        self.income('50', cancelled_at=timezone.now())
        self.assertEqual([(row['k'], row['a']) for row in self.facts()], [('e', 3000)])

    def test_admin_sees_every_branch_and_a_picked_one_filters(self):
        self.expense('30')
        self.expense('20', branch=self.loma)
        self.assertEqual({row['b'] for row in self.facts()}, {self.branch.pk, self.loma.pk})
        picked = self.facts(f'?sucursal={self.loma.pk}')
        self.assertTrue(picked)
        self.assertEqual({row['b'] for row in picked}, {self.loma.pk})

    def test_manager_only_gets_their_branch_even_if_asking_for_another(self):
        self.expense('30')
        self.expense('20', branch=self.loma)
        org, foreign_branch = self.foreign_org()
        Expense.objects.create(
            organization=org, category='rent', amount=D('999'), date=self.today, branch=foreign_branch)
        manager = self.manager_in(self.loma)
        rows = self.facts(f'?sucursal={self.branch.pk}', user=manager)
        self.assertEqual([(row['b'], row['a']) for row in rows], [(self.loma.pk, 2000)])

    def test_sale_income_carries_methods_and_payments_become_p_rows(self):
        sale = self.paid_sale()
        self.assertEqual(sale.total, D('100'))
        self.pay(sale, 'cash', '60')
        self.pay(sale, 'card_debit', '40')
        by_kind = {}
        for row in self.facts():
            by_kind.setdefault(row['k'], []).append(row)
        self.assertEqual(by_kind['i'], [{
            'd': self.today.isoformat(), 'k': 'i', 'c': 'sale', 'b': self.branch.pk,
            'a': 10000, 'm': ['card_debit', 'cash'],
        }])
        self.assertEqual({row['c']: row['a'] for row in by_kind['p']}, {'cash': 6000, 'card_debit': 4000})
        self.assertEqual(by_kind['v'][0]['a'], 1)
        self.assertEqual(by_kind['v'][0]['m'], ['card_debit', 'cash'])

    def test_cash_change_is_not_counted_as_collected(self):
        sale = self.paid_sale()
        Sale.objects.filter(pk=sale.pk).update(change_amount=D('100'))
        self.pay(sale, 'cash', '200')
        payments = [row for row in self.facts() if row['k'] == 'p']
        self.assertEqual([(row['c'], row['a']) for row in payments], [('cash', 10000)])

    def test_unpaid_and_cancelled_sales_are_not_counted(self):
        pending = Sale.objects.create(
            organization=self.org, branch=self.branch, created_by=self.admin, status='pending')
        self.pay(pending, 'cash', '50')
        cancelled = self.paid_sale()
        self.pay(cancelled, 'cash', '100')
        Sale.objects.filter(pk=cancelled.pk).update(status='cancelled')
        self.assertEqual([row for row in self.facts() if row['k'] in ('v', 'p')], [])

    def test_movement_without_branch_is_kept_for_the_admin_only(self):
        Expense.objects.create(
            organization=self.org, category='rent', amount=D('5'), date=self.today, branch=None)
        self.assertEqual([row['b'] for row in self.facts()], [None])
        manager = self.manager_in(self.loma)
        self.assertEqual(self.facts(user=manager), [])


class LabelsTests(BoardCase):
    def test_labels_name_codes_and_include_unassigned_branch(self):
        names = board.labels(self.period())
        self.assertEqual(names['branches']['null'], 'Sin sucursal')
        self.assertEqual(names['branches'][str(self.branch.pk)], 'Matriz')
        self.assertEqual(names['categories']['rent'], 'Renta')
        self.assertEqual(names['income_types']['service'], 'Servicio')
        self.assertEqual(names['methods']['cash'], 'Efectivo')

    def test_manager_labels_do_not_leak_other_branches(self):
        manager = self.manager_in(self.loma)
        names = board.labels(self.period(user=manager))
        self.assertEqual(names['branches'], {str(self.loma.pk): 'La Loma', 'null': 'Sin sucursal'})
