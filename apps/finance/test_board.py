"""Tablero de Finanzas: los hechos que alimentan las gráficas, el resumen y el detalle."""
import json
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.conf import settings
from django.test import RequestFactory, SimpleTestCase
from django.urls import reverse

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


CASES_PATH = settings.BASE_DIR / 'tests' / 'board_cases.json'


def shared_cases():
    return json.loads(CASES_PATH.read_text(encoding='utf-8'))


class SummarizeTests(SimpleTestCase):
    def test_shared_cases(self):
        for case in shared_cases():
            with self.subTest(case['name']):
                result = board.summarize(case['facts'], case['month'], case['filters'], case['today'])
                self.assertEqual(result, case['expected'])

    def test_previous_period_of_a_past_month_is_the_whole_previous_month(self):
        facts = shared_cases()[0]['facts']
        # Diciembre ya pasó: se compara con noviembre completo, incluido el gasto del 25.
        past = board.summarize(facts, '2026-12', today='2027-01-15')
        self.assertEqual(past['cards']['spent']['prev'], 13999)
        # Diciembre en curso al día 20: solo los días 1 a 20 de noviembre.
        current = board.summarize(facts, '2026-12', today='2026-12-20')
        self.assertEqual(current['cards']['spent']['prev'], 4000)

    def test_today_defaults_to_the_local_date(self):
        from django.utils import timezone
        month = f'{timezone.localdate():%Y-%m}'
        self.assertEqual(board.summarize([], month)['daily'][-1]['d'], timezone.localdate().isoformat())


class DetailTests(BoardCase):
    def test_detail_groups_cash_sales_and_lists_manual_rows(self):
        sale = self.paid_sale()
        self.pay(sale, 'cash', '100')
        income = self.income('30')
        expense = self.expense('40', description='Renta de diciembre')
        detail = board.detail_rows(self.period())
        self.assertFalse(detail['capped'])
        rows = {row['kind'] + ':' + row['cat']: row for row in detail['rows']}
        self.assertEqual(len(detail['rows']), 3)

        cash = rows['i:sale']
        self.assertEqual(cash['concept'], 'Ventas de la caja')
        self.assertEqual((cash['cents'], cash['count'], cash['methods']), (10000, 1, ['cash']))
        self.assertEqual((cash['branch'], cash['branch_id']), ('Matriz', self.branch.pk))
        self.assertIsNone(cash['edit_url'])
        day = self.today.isoformat()
        self.assertEqual(cash['sales_url'], f'{reverse("sales:sale_list")}?from={day}&to={day}')

        manual = rows['i:service']
        self.assertEqual((manual['concept'], manual['cents'], manual['edit_url']),
                         ('Servicio', 3000, reverse('finance:income_edit', args=[income.pk])))
        self.assertIsNone(manual['sales_url'])

        spent = rows['e:rent']
        self.assertEqual((spent['concept'], spent['note'], spent['cents']), ('Renta', 'Renta de diciembre', 4000))
        self.assertEqual(spent['edit_url'], reverse('finance:expense_edit', args=[expense.pk]))

    def test_cash_sales_with_different_payment_methods_stay_in_separate_rows(self):
        first, second = self.paid_sale(), self.paid_sale()
        self.pay(first, 'cash', '100')
        self.pay(second, 'cash', '60')
        self.pay(second, 'card_debit', '40')
        rows = board.detail_rows(self.period())['rows']
        self.assertEqual(sorted((row['methods'], row['count']) for row in rows),
                         [(['card_debit', 'cash'], 1), (['cash'], 1)])

    def test_expense_from_a_purchase_cannot_be_edited_here(self):
        from apps.inventory.models import PurchaseOrder, Supplier
        supplier = Supplier.objects.create(organization=self.org, name='Proveedor')
        bought = self.expense('50', category='merchandise')
        PurchaseOrder.objects.create(
            organization=self.org, supplier=supplier, number='C-1', date=self.today, expense=bought)
        loose = self.expense('10')
        rows = {row['cents']: row for row in board.detail_rows(self.period())['rows']}
        self.assertIsNone(rows[5000]['edit_url'])
        self.assertEqual(rows[1000]['edit_url'], reverse('finance:expense_edit', args=[loose.pk]))

    def test_detail_totals_match_facts(self):
        sale = self.paid_sale()
        self.pay(sale, 'cash', '100')
        self.income('30.25')
        self.expense('40.10')
        self.expense('5', category='supplies')
        self.expense('9', date=self.last_month)
        period = self.period()
        month = f'{self.today:%Y-%m}'
        from_facts = {'i': 0, 'e': 0}
        for row in board.facts(period):
            if row['d'][:7] == month and row['k'] in from_facts:
                from_facts[row['k']] += row['a']
        from_detail = {'i': 0, 'e': 0}
        for row in board.detail_rows(period)['rows']:
            from_detail[row['kind']] += row['cents']
        self.assertEqual(from_detail, from_facts)
        self.assertEqual(from_detail, {'i': 13025, 'e': 4510})

    def test_detail_is_capped(self):
        for _ in range(5):
            self.expense('1')
        with mock.patch.object(board, 'DETAIL_LIMIT', 3):
            detail = board.detail_rows(self.period())
        self.assertEqual(len(detail['rows']), 3)
        self.assertTrue(detail['capped'])

    def test_detail_text_is_not_trusted(self):
        self.expense('5', description='<img src=x onerror=alert(1)>')
        rows = board.detail_rows(self.period())['rows']
        self.assertEqual(rows[0]['note'], '<img src=x onerror=alert(1)>')

    def test_board_bundles_facts_labels_summary_and_detail(self):
        self.expense('30')
        data = board.board(self.period())
        self.assertEqual(data['month'], f'{self.today:%Y-%m}')
        self.assertEqual(data['today'], self.today.isoformat())
        self.assertFalse(data['restricted'])
        self.assertEqual(data['facts'], board.facts(self.period()))
        self.assertEqual(data['labels'], board.labels(self.period()))
        self.assertEqual(data['summary']['cards']['spent']['cur'], 3000)
        self.assertEqual(len(data['detail']['rows']), 1)


# Los mismos casos que tests/js/finance_board.test.js: la tarjeta se ve igual con o sin JavaScript.
CARD_CASES = json.loads((settings.BASE_DIR / 'tests' / 'card_cases.json').read_text(encoding='utf-8'))


class CardViewTests(SimpleTestCase):
    def test_card_text_and_tone(self):
        for case in CARD_CASES:
            with self.subTest(**{k: case[k] for k in ('key', 'cur', 'prev')}):
                card = board.card_view(case['key'], case['cur'], case['prev'])
                self.assertEqual(
                    (card['value'], card['delta'], card['tone']), (case['value'], case['delta'], case['tone']))

    def test_label_and_negative_flag(self):
        self.assertEqual(board.card_view('left', -500, 1000)['label'], 'Quedó')
        self.assertTrue(board.card_view('left', -500, 1000)['negative'])
        self.assertFalse(board.card_view('left', 0, 1000)['negative'])
        self.assertEqual([card['label'] for card in board.card_rows(shared_cases()[0]['expected']['cards'])],
                         ['Entró', 'Salió', 'Quedó', 'Ventas'])


class TablesTests(SimpleTestCase):
    def test_text_tables_use_the_names_and_keep_every_figure(self):
        expected = shared_cases()[0]['expected']
        names = {
            'categories': {'rent': 'Renta', 'merchandise': 'Mercancía'},
            'methods': {'cash': 'Efectivo', 'card_debit': 'Tarjeta débito'},
            'branches': {'1': 'Matriz', '2': 'La Loma', 'null': 'Sin sucursal'},
        }
        tables = board.tables(expected, names)
        self.assertEqual(tables['categories'], [{'label': 'Renta', 'total': 4000}, {'label': 'Mercancía', 'total': 2500}])
        self.assertEqual(tables['methods'][1], {'label': 'Tarjeta débito', 'total': 3000})
        self.assertEqual(tables['branches'][0], {'label': 'Matriz', 'entered': 15000, 'spent': 4000, 'left': 11000})
        self.assertEqual(len(tables['daily']), 20)
        self.assertEqual(tables['daily'][4], {'day': 5, 'entered': 15000, 'spent': 4000})
        self.assertEqual(tables['months'][-1], {'label': 'dic 2026', 'entered': 18000, 'spent': 6500})
        self.assertEqual(len(tables['months']), 6)

    def test_unknown_codes_and_the_unassigned_branch_still_get_a_name(self):
        summary = {'daily': [], 'months': [], 'categories': [{'c': 'raro', 'total': 1}], 'methods': [],
                   'branches': [{'b': None, 'entered': 0, 'spent': 5}]}
        tables = board.tables(summary, {'categories': {}, 'methods': {}, 'branches': {'null': 'Sin sucursal'}})
        self.assertEqual(tables['categories'][0]['label'], 'raro')
        self.assertEqual(tables['branches'][0]['label'], 'Sin sucursal')
