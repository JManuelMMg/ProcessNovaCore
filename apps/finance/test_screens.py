"""Pantallas de Finanzas: resumen del mes, gastos, ingresos y facturas."""
from datetime import timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from apps.users.models import Branch, Organization
from apps.users.testing import TenantTestCase

from .models import Expense, Income
from .templatetags.money import money

D = Decimal


class MoneyCase(TenantTestCase):
    """Dos sucursales: Matriz (la del administrador) y La Loma."""

    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.last_month = self.today.replace(day=1) - timedelta(days=1)
        self.loma = Branch.objects.create(organization=self.org, name='La Loma')

    def expense(self, amount, category='rent', branch=None, **fields):
        fields.setdefault('date', self.today)
        return Expense.objects.create(
            organization=self.org, category=category, amount=D(amount),
            branch=branch or self.branch, **fields,
        )

    def income(self, amount, branch=None, **fields):
        fields.setdefault('date', self.today)
        fields.setdefault('type', 'service')
        return Income.objects.create(
            organization=self.org, amount=D(amount), branch=branch or self.branch, **fields,
        )

    def manager_in(self, branch):
        manager = self.make_user('encargado', 'branch_manager')
        manager.membership.branch = branch
        manager.membership.save()
        self.client.force_login(manager)
        return manager

    def foreign_org(self):
        org = Organization.objects.create(
            name='Otra', rfc='XEXX010101000', razon_social='Otra SA',
            regimen_fiscal='601', codigo_postal='01000',
        )
        return org, Branch.objects.create(organization=org, name='Ajena')


class MoneyFilterTests(TenantTestCase):
    def test_money_is_grouped_and_signed(self):
        self.assertEqual(money(D('4300')), '$4,300.00')
        self.assertEqual(money(D('-5')), '−$5.00')
        self.assertEqual(money(0), '$0.00')
        self.assertEqual(money(None), '$0.00')


class SummaryTests(MoneyCase):
    def summary(self, query=''):
        response = self.client.get(reverse('finance:dashboard') + query)
        self.assertEqual(response.status_code, 200)
        return response

    def test_summary_adds_up(self):
        self.paid_sale()
        self.income('50')
        self.expense('30')
        self.expense('20', 'merchandise')
        response = self.summary()
        totals = [response.context[key] for key in ('sales', 'other', 'entered', 'spent', 'left')]
        self.assertEqual(totals, [100, 50, 150, 50, 100])
        self.assertEqual(response.context['categories'], [('Renta', D('30')), ('Mercancía', D('20'))])
        self.assertContains(response, '$100.00')

    def test_summary_only_counts_the_chosen_month(self):
        self.expense('30')
        self.expense('7', date=self.last_month)
        self.assertEqual(self.summary().context['spent'], 30)
        self.assertEqual(self.summary(f'?mes={self.last_month:%Y-%m}').context['spent'], 7)

    def test_bad_or_future_month_shows_the_current_one(self):
        for month in ('abc', '2099-01', '2026-13', '0001-01', ''):
            period = self.summary(f'?mes={month}').context['period']
            self.assertEqual(period.month, self.today.replace(day=1), month)

    def test_admin_sees_each_branch_and_can_pick_one(self):
        self.expense('30')
        self.expense('20', branch=self.loma)
        rows = {row['name']: (row['entered'], row['spent'], row['left'])
                for row in self.summary().context['by_branch']}
        self.assertEqual(rows, {'Matriz': (0, 30, -30), 'La Loma': (0, 20, -20)})
        picked = self.summary(f'?sucursal={self.loma.pk}')
        self.assertEqual(picked.context['spent'], 20)
        self.assertEqual(picked.context['by_branch'], [])

    def test_a_foreign_branch_is_ignored(self):
        self.expense('30')
        org, branch = self.foreign_org()
        Expense.objects.create(
            organization=org, category='rent', amount=D('999'), date=self.today, branch=branch)
        for wanted in (branch.pk, 'x', '²'):
            response = self.summary(f'?sucursal={wanted}')
            self.assertEqual(response.context['spent'], 30)
            self.assertNotContains(response, 'Ajena')

    def test_manager_sees_only_their_branch(self):
        self.expense('30')
        self.expense('20', branch=self.loma)
        self.manager_in(self.loma)
        for query in ('', f'?sucursal={self.branch.pk}'):
            response = self.summary(query)
            self.assertEqual(response.context['spent'], 20)
            self.assertEqual(response.context['by_branch'], [])
            self.assertNotContains(response, 'name="sucursal"')

    def test_cancelled_is_not_counted(self):
        self.expense('30')
        self.expense('40', cancelled_at=timezone.now())
        self.assertEqual(self.summary().context['spent'], 30)
