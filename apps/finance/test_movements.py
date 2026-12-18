"""Ingresos y gastos: sucursal, autor, anulación y quién ve qué."""
from importlib import import_module

from django.apps import apps
from django.urls import reverse

from apps.users.testing import TenantTestCase

from .models import Income


class SaleIncomeTests(TenantTestCase):
    def test_sale_income_keeps_branch_and_cashier(self):
        income = self.paid_sale().incomes.get()
        self.assertEqual(income.branch, self.branch)
        self.assertEqual(income.created_by, self.admin)

    def test_cancellation_income_keeps_branch(self):
        sale = self.paid_sale()
        self.client.post(reverse('sales:sale_cancel', args=[sale.pk]))
        self.assertEqual(sale.incomes.get(type='refund').branch, self.branch)

    def test_old_sale_incomes_take_the_sale_branch(self):
        sale = self.paid_sale()
        Income.objects.filter(sale=sale).update(branch=None)
        migration = import_module('apps.finance.migrations.0008_income_branch_from_sale')
        migration.fill_income_branch(apps, None)
        self.assertEqual(sale.incomes.get().branch, self.branch)
