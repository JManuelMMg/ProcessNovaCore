"""El tablero de Finanzas: indicadores contra el mes anterior y los datos de cada gráfica."""
from datetime import timedelta

from django.urls import reverse

from .test_screens import D, MoneyCase


class DashboardChartTests(MoneyCase):
    def page(self, query=''):
        return self.client.get(reverse('finance:dashboard') + query)

    def test_each_figure_is_compared_with_the_same_days_of_last_month(self):
        self.income('150')
        self.expense('50')
        self.expense('40', date=self.last_month.replace(day=1))
        context = self.page().context
        kpis = {kpi['label']: kpi for kpi in context['kpis']}
        self.assertEqual([k for k in kpis], ['Entró', 'Salió', 'Quedó', 'Margen'])
        self.assertEqual((kpis['Salió']['value'], kpis['Salió']['delta'], kpis['Salió']['good']), ('$50.00', '+25%', False))
        self.assertIsNone(kpis['Entró']['delta'])  # sin nada con qué comparar
        self.assertEqual(kpis['Margen']['value'], '67%')

    def test_six_months_and_the_daily_running_total(self):
        self.income('100', date=self.today.replace(day=1))
        self.expense('30', date=self.last_month.replace(day=1))
        context = self.page().context
        months = context['by_month']
        self.assertEqual(len(months), 6)
        self.assertEqual((months[-1]['a'], months[-1]['b'], months[-2]['b']), (100, 0, 30))
        days = context['running']
        self.assertEqual(len(days), self.today.day)
        self.assertEqual((days[0]['a'], days[-1]['a'], days[-1]['b']), (100, 100, 0))

    def test_charts_respect_the_branch_and_hide_cancelled(self):
        self.expense('30', branch=self.loma)
        self.expense('99', cancelled_at=self.now())
        context = self.page(f'?sucursal={self.loma.pk}').context
        self.assertEqual(context['by_month'][-1]['b'], 30)
        self.assertEqual([row['value'] for row in context['by_category']], [30])

    def test_sales_by_payment_method_and_the_canvases(self):
        sale = self.paid_sale()
        sale.payments.create(organization=self.org, method='cash', amount=D('100'))
        response = self.page()
        self.assertEqual([(row['label'], row['value']) for row in response.context['by_payment']], [('Efectivo', 100.0)])
        html = response.content.decode()
        self.assertIn('PNModules.init(document)', html)
        for kind in ('pair', 'lines', 'rows'):
            self.assertIn(f'data-chart="{kind}"', html)

    def test_change_is_returned_not_counted_as_money_in(self):
        sale = self.paid_sale()
        sale.change_amount = D('400')
        sale.save(update_fields=['change_amount'])
        sale.payments.create(organization=self.org, method='cash', amount=D('500'))
        self.assertEqual(self.page().context['by_payment'][0]['value'], 100.0)

    def now(self):
        from django.utils import timezone
        return timezone.now()
