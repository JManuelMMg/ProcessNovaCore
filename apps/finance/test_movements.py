"""Ingresos y gastos: sucursal, autor, anulación y quién ve qué."""
from decimal import Decimal
from importlib import import_module
from types import SimpleNamespace
from unittest import mock

from django.apps import apps
from django.urls import reverse
from django.utils import timezone

from apps.ai_engine import services
from apps.users.models import Branch
from apps.users.testing import TenantTestCase

from .models import Expense, Income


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


class ScopeTests(TenantTestCase):
    """Matriz gasta 100; La Loma gasta 30 y tiene 50 anulados."""

    def setUp(self):
        super().setUp()
        self.loma = Branch.objects.create(organization=self.org, name='La Loma')
        self.manager = self.make_user('encargado', 'branch_manager')
        self.manager.membership.branch = self.loma
        self.manager.membership.save()
        self.expense('100', self.branch)
        self.expense('30', self.loma)
        self.expense('50', self.loma, cancelled_at=timezone.now())

    def expense(self, amount, branch, **fields):
        return Expense.objects.create(
            organization=self.org, category='rent', amount=Decimal(amount),
            date=timezone.localdate(), branch=branch, **fields,
        )

    def stats(self):
        return self.client.get(reverse('finance:api_finance_stats')).json()

    def test_api_leaves_cancelled_out(self):
        self.assertEqual(self.stats()['total_expense'], 130)

    def test_api_shows_a_manager_only_their_branch(self):
        self.paid_sale()
        self.client.force_login(self.manager)
        stats = self.stats()
        self.assertEqual(stats['total_expense'], 30)
        self.assertEqual(stats['total_income'], 0)
        self.assertEqual(stats['total_sales'], 0)

    def test_assistant_follows_the_same_rules(self):
        self.assertEqual(services.analizar_finanzas(self.org)['resumen']['total_gastos'], 130)
        own = services.analizar_finanzas(self.org, user=self.manager)
        self.assertEqual(own['resumen']['total_gastos'], 30)

    def test_assistant_endpoint_uses_the_caller(self):
        self.client.force_login(self.manager)
        response = self.client.post(
            reverse('ai_engine:api_analizar_finanzas'), '{}', content_type='application/json')
        self.assertEqual(response.json()['resumen']['total_gastos'], 30)

    def test_assistant_chat_uses_the_caller(self):
        call = SimpleNamespace(id='t1', function=SimpleNamespace(
            name='analizar_finanzas', arguments='{"user": null}'))
        replies = [SimpleNamespace(content='', tool_calls=[call]),
                   SimpleNamespace(content='listo', tool_calls=None)]
        with mock.patch.object(services, 'call_gemma_with_function_calling', side_effect=replies):
            result = services.chat_with_ai('¿cómo vamos?', user=self.manager, organization=self.org)
        self.assertEqual(result['tool_result']['resumen']['total_gastos'], 30)
