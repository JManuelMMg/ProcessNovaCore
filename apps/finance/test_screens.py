"""Pantallas de Finanzas: resumen del mes, gastos, ingresos y facturas."""
import json
import re
from datetime import timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from apps.users.models import Branch, Organization
from apps.users.testing import TenantTestCase

from . import cfdi
from .models import Expense, Income, Invoice
from .templatetags.money import cents, money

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

    def test_cents_are_written_as_pesos(self):
        self.assertEqual(cents(430000), '$4,300.00')
        self.assertEqual(cents(-500), '−$5.00')
        self.assertEqual(cents(5), '$0.05')
        self.assertEqual(cents(None), '$0.00')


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


class ExpenseTests(MoneyCase):
    def post_expense(self, **data):
        data = {'amount': '120.50', 'category': 'merchandise', 'date': self.today.isoformat(),
                'branch': self.branch.pk, 'description': 'Huevo', **data}
        return self.client.post(reverse('finance:expense_list'), data)

    def void(self, expense, reason):
        return self.client.post(reverse('finance:expense_void', args=[expense.pk]), {'reason': reason})

    def test_form_is_in_spanish(self):
        response = self.client.get(reverse('finance:expense_list'))
        for label in ('Monto', 'Categoría', 'Fecha', 'Sucursal', 'Nota'):
            self.assertContains(response, f'>{label}')
        self.assertNotContains(response, '>Category')

    def test_lists_read_well(self):
        response = self.client.get(reverse('finance:expense_list'))
        self.assertContains(response, '>Matriz</option>')
        self.assertContains(response, '>Elige categoría…</option>')
        self.assertNotContains(response, '---------')
        self.assertNotContains(response, 'Matriz (Org)')

    def test_records_an_expense(self):
        response = self.post_expense()
        expense = Expense.objects.get()
        self.assertEqual(
            (expense.amount, expense.category, expense.branch, expense.created_by),
            (D('120.50'), 'merchandise', self.branch, self.admin))
        self.assertRedirects(
            response, f'{reverse("finance:expense_list")}?mes={self.today:%Y-%m}',
            fetch_redirect_response=False)

    def test_manager_always_records_in_their_branch(self):
        self.manager_in(self.loma)
        self.post_expense(branch=self.branch.pk)
        self.assertEqual(Expense.objects.get().branch, self.loma)

    def test_rejects_bad_amounts_and_future_dates(self):
        tomorrow = (self.today + timedelta(days=1)).isoformat()
        for data in ({'amount': '0'}, {'amount': '-5'}, {'amount': '1.234'}, {'date': tomorrow}):
            response = self.post_expense(**data)
            self.assertEqual(response.status_code, 200, data)
            self.assertTrue(response.context['form'].errors, data)
        self.assertEqual(Expense.objects.count(), 0)

    def test_rejects_a_foreign_branch(self):
        _, branch = self.foreign_org()
        response = self.post_expense(branch=branch.pk)
        self.assertTrue(response.context['form'].errors)
        self.assertEqual(Expense.objects.count(), 0)

    def test_corrects_an_expense(self):
        expense = self.expense('30')
        url = reverse('finance:expense_edit', args=[expense.pk])
        page = self.client.get(url)
        self.assertContains(page, 'Corregir gasto')
        self.assertContains(page, 'value="30.00"')
        self.client.post(url, {'amount': '45', 'category': 'rent', 'branch': self.loma.pk,
                               'date': self.today.isoformat(), 'description': ''})
        expense = Expense.objects.get()
        self.assertEqual((expense.amount, expense.branch), (D('45'), self.loma))
        self.assertIsNone(expense.created_by)

    def test_cannot_correct_cancelled_or_foreign(self):
        cancelled = self.expense('1', cancelled_at=timezone.now())
        other_branch = self.expense('2')
        org, branch = self.foreign_org()
        foreign = Expense.objects.create(
            organization=org, category='rent', amount=D('3'), date=self.today, branch=branch)
        for expense in (cancelled, foreign):
            url = reverse('finance:expense_edit', args=[expense.pk])
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.void(foreign, 'x').status_code, 404)
        self.manager_in(self.loma)
        url = reverse('finance:expense_edit', args=[other_branch.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.void(other_branch, 'x').status_code, 404)

    def test_void_keeps_who_when_and_why(self):
        expense = self.expense('30')
        self.void(expense, '  Capturado dos veces  ')
        expense.refresh_from_db()
        self.assertEqual((expense.cancel_reason, expense.cancelled_by),
                         ('Capturado dos veces', self.admin))
        self.assertIsNotNone(expense.cancelled_at)

    def test_void_needs_a_reason(self):
        expense = self.expense('30')
        self.void(expense, '   ')
        expense.refresh_from_db()
        self.assertIsNone(expense.cancelled_at)

    def test_second_void_keeps_the_first(self):
        expense = self.expense('30')
        self.void(expense, 'Primero')
        expense.refresh_from_db()
        first = expense.cancelled_at
        self.void(expense, 'Segundo')
        expense.refresh_from_db()
        self.assertEqual((expense.cancel_reason, expense.cancelled_at), ('Primero', first))

    def test_void_only_by_post(self):
        expense = self.expense('30')
        response = self.client.get(reverse('finance:expense_void', args=[expense.pk]))
        self.assertEqual(response.status_code, 405)

    def test_list_shows_cancelled_but_does_not_add_them(self):
        self.expense('30')
        self.expense('40', cancelled_at=timezone.now(), cancel_reason='Doble',
                     cancelled_by=self.admin)
        response = self.client.get(reverse('finance:expense_list'))
        self.assertEqual(response.context['total'], 30)
        for text in ('Anulado', 'Doble', '$40.00'):
            self.assertContains(response, text)


class IncomeTests(MoneyCase):
    def post_income(self, **data):
        data = {'amount': '50', 'type': 'service', 'date': self.today.isoformat(),
                'branch': self.branch.pk, 'description': 'Recargas', **data}
        return self.client.post(reverse('finance:income_list'), data)

    def listing(self):
        return self.client.get(reverse('finance:income_list'))

    def test_records_other_income(self):
        self.post_income()
        income = Income.objects.get()
        self.assertEqual((income.amount, income.type, income.branch, income.created_by),
                         (50, 'service', self.branch, self.admin))
        self.assertContains(self.listing(), 'Recargas')

    def test_cannot_record_a_sale_by_hand(self):
        response = self.post_income(type='sale')
        self.assertTrue(response.context['form'].errors)
        self.assertEqual(Income.objects.count(), 0)

    def test_sales_are_grouped_by_day_and_branch(self):
        self.paid_sale()
        self.paid_sale()
        response = self.listing()
        [row] = response.context['rows']
        self.assertEqual((row['total'], row['count'], row['branch']), (200, 2, 'Matriz'))
        self.assertEqual(response.context['total'], 200)
        self.assertContains(response, '2 ventas')
        day = self.today.isoformat()
        self.assertContains(response, f'{reverse("sales:sale_list")}?from={day}&amp;to={day}')

    def test_cancelled_sale_shows_as_cancellation(self):
        sale = self.paid_sale()
        self.client.post(reverse('sales:sale_cancel', args=[sale.pk]))
        response = self.listing()
        [row] = response.context['rows']
        self.assertEqual((row['total'], row['count'], row['cancellations']), (0, 1, 1))
        self.assertContains(response, '1 venta · 1 cancelación')

    def test_sale_incomes_cannot_be_changed_here(self):
        income = self.paid_sale().incomes.get()
        edit = self.client.get(reverse('finance:income_edit', args=[income.pk]))
        void = self.client.post(reverse('finance:income_void', args=[income.pk]), {'reason': 'x'})
        self.assertEqual((edit.status_code, void.status_code), (404, 404))
        income.refresh_from_db()
        self.assertIsNone(income.cancelled_at)


class NoStampTests(TenantTestCase):
    """Nada timbra de verdad todavía: ninguna pantalla puede decir lo contrario."""

    def invoice(self):
        invoice = cfdi.create_invoice_from_sale(self.paid_sale(), self.customer, self.org)
        invoice.cfdi_status = invoice.status = 'stamped'
        invoice.cfdi_uuid = 'ABCD-FALSO-1234'
        invoice.xml_content = '<cfdi/>'
        invoice.save()
        return invoice

    def test_invoices_say_they_are_not_stamped(self):
        invoice = self.invoice()
        detail = self.client.get(reverse('finance:invoice_detail', args=[invoice.pk]))
        self.assertContains(detail, 'Sin timbrar · sin validez fiscal')
        for text in ('Timbrar CFDI', 'Descargar XML', 'ABCD-FALSO-1234', 'Timbrada'):
            self.assertNotContains(detail, text)
        listing = self.client.get(reverse('finance:invoice_list'))
        self.assertContains(listing, 'Sin validez fiscal')
        self.assertContains(listing, 'Emitida')
        self.assertNotContains(listing, 'Timbrada')

    def test_stamp_and_xml_addresses_are_gone(self):
        invoice = self.invoice()
        for action in ('stamp', 'xml'):
            url = f'/finance/invoices/{invoice.pk}/{action}/'
            self.assertEqual(self.client.post(url).status_code, 404, url)

    def test_a_sale_is_not_invoiced_twice(self):
        sale = self.paid_sale()
        url = reverse('finance:invoice_from_sale', args=[sale.pk])
        self.client.post(url, {'customer': self.customer.pk})
        invoice = Invoice.objects.get()
        for response in (self.client.get(url), self.client.post(url, {'customer': self.customer.pk})):
            self.assertRedirects(
                response, reverse('finance:invoice_detail', args=[invoice.pk]),
                fetch_redirect_response=False)
        self.assertEqual(Invoice.objects.count(), 1)


class BoardScreenTests(MoneyCase):
    def page(self, query='', user=None):
        response = self.client.get(reverse('finance:dashboard') + query)
        self.assertEqual(response.status_code, 200)
        return response

    def payload(self, response):
        match = re.search(
            r'<script id="board-data" type="application/json">(.*?)</script>',
            response.content.decode(), re.S)
        self.assertIsNotNone(match, 'falta el JSON del tablero en la página')
        return json.loads(match.group(1))

    def test_summary_context_keys_survive_and_board_is_added(self):
        self.expense('30')
        context = self.page().context
        for key in ('sales', 'other', 'entered', 'spent', 'left', 'categories', 'by_branch', 'period'):
            self.assertIn(key, context)
        self.assertIn('board', context)
        self.assertEqual(context['board']['summary']['cards']['spent']['cur'], 3000)

    def test_cards_match_the_expense_and_income_tabs(self):
        self.paid_sale()
        self.income('50')
        self.expense('30')
        cards = self.page().context['board']['summary']['cards']
        income_total = self.client.get(reverse('finance:income_list')).context['total']
        expense_total = self.client.get(reverse('finance:expense_list')).context['total']
        self.assertEqual((cards['entered']['cur'], cards['spent']['cur']),
                         (int(income_total * 100), int(expense_total * 100)))
        self.assertEqual((cards['entered']['cur'], cards['spent']['cur'], cards['left']['cur'], cards['sales']['cur']),
                         (15000, 3000, 12000, 1))

    def test_cards_are_written_in_the_page_without_javascript(self):
        self.income('50')
        self.expense('30')
        response = self.page()
        self.assertContains(response, '$50.00')
        self.assertContains(response, '$30.00')
        self.assertContains(response, '$20.00')
        self.assertContains(response, 'Quedó')

    def test_board_data_is_in_the_page_and_json_is_safe(self):
        hostile = '<img src=x onerror=alert(1)>'
        sneaky = '</script><script>alert(1)</script>'
        Branch.objects.filter(pk=self.loma.pk).update(name=hostile)
        self.expense('30', description=sneaky)
        self.expense('20', branch=self.loma, description=hostile)
        response = self.page()
        self.assertContains(response, 'id="board-data"')
        self.assertNotContains(response, hostile)
        self.assertNotContains(response, sneaky)
        data = self.payload(response)
        self.assertEqual(data['labels']['branches'][str(self.loma.pk)], hostile)
        self.assertEqual(data['month'], f'{self.today:%Y-%m}')
        self.assertEqual(sorted(row['b'] for row in data['facts']), sorted([self.branch.pk, self.loma.pk]))

    def test_manager_payload_has_no_other_branch(self):
        self.expense('30')
        self.expense('20', branch=self.loma)
        org, foreign = self.foreign_org()
        Expense.objects.create(
            organization=org, category='rent', amount=D('999'), date=self.today, branch=foreign)
        self.manager_in(self.loma)
        response = self.page()
        data = self.payload(response)
        self.assertEqual({row['b'] for row in data['facts']}, {self.loma.pk})
        self.assertEqual(set(data['labels']['branches']), {str(self.loma.pk), 'null'})
        self.assertTrue(data['restricted'])
        self.assertFalse(data['branchesChart'])
        self.assertNotContains(response, 'Ajena')
        self.assertNotIn('Matriz', json.dumps(data))

    def test_branches_chart_only_for_an_admin_looking_at_all_branches(self):
        self.expense('30')
        self.assertTrue(self.payload(self.page())['branchesChart'])
        self.assertFalse(self.payload(self.page(f'?sucursal={self.loma.pk}'))['branchesChart'])

    def test_empty_month_renders_an_empty_state(self):
        response = self.page()
        self.assertContains(response, 'Todavía no hay movimientos este mes')
        self.assertEqual(response.context['board']['summary']['cards']['entered']['cur'], 0)
        self.assertTrue(response.context['board']['summary']['empty'])

    def test_no_javascript_view_has_all_fallback_tables(self):
        self.paid_sale()
        self.expense('30')
        self.expense('20', 'merchandise', branch=self.loma)
        response = self.page()
        for caption in ('Día por día', 'Gastos por categoría', 'Últimos 6 meses', 'Cómo te pagan', 'Por sucursal'):
            self.assertContains(response, caption)
        for text in ('Renta', 'Mercancía', 'La Loma', 'Matriz', '$30.00', '$20.00'):
            self.assertContains(response, text)

    def test_detail_lists_every_movement_with_data_attributes(self):
        self.expense('30', description='Renta de diciembre')
        response = self.page()
        self.assertContains(response, 'data-kind="e"')
        self.assertContains(response, 'data-cat="rent"')
        self.assertContains(response, f'data-branch="{self.branch.pk}"')
        self.assertContains(response, 'data-cents="3000"')
        self.assertContains(response, 'Renta de diciembre')

    def test_detail_cap_shows_a_notice(self):
        from unittest import mock
        from . import board
        for _ in range(3):
            self.expense('1')
        with mock.patch.object(board, 'DETAIL_LIMIT', 2):
            response = self.page()
        self.assertContains(response, 'Se muestran los 2 movimientos más recientes')
