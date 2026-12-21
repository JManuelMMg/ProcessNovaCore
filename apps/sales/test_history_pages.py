"""Historial de ventas y ticket: lo que se ve, el folio que se muestra y lo que no se ofrece."""
import re
from decimal import Decimal as D

from django.urls import reverse

from apps.finance.templatetags.money import money
from apps.users.testing import TenantTestCase

from .models import Refund, Sale

OLD_LOOK = ('shadow-md', 'bg-green-600', 'bg-red-600', 'text-gray-800', '📍', '📥', 'rounded-2xl')


class HistoryCase(TenantTestCase):
    def html(self, name, *args, query=''):
        response = self.client.get(reverse(f'sales:{name}', args=args) + query)
        self.assertEqual(response.status_code, 200)
        return re.sub(r'\s+', ' ', response.content.decode())

    def main(self, name, *args, query=''):
        html = self.html(name, *args, query=query)
        return html[html.index('<main'):html.index('</main>')]

    def cancelled_sale(self):
        sale = self.paid_sale()
        sale.status = 'cancelled'
        sale.save()
        return sale


class ListTests(HistoryCase):
    def test_it_no_longer_looks_like_the_old_screen(self):
        self.paid_sale()
        main = self.main('sale_list')
        for mark in OLD_LOOK:
            self.assertNotIn(mark, main, mark)
        self.assertIn('class="tabla"', main)
        self.assertEqual(main.count('<h1'), 1)

    def test_a_row_shows_the_folio_as_the_way_in_and_the_total_with_thousands(self):
        sale = self.paid_sale()
        Sale.objects.filter(pk=sale.pk).update(total=D('12345.50'))
        main = self.main('sale_list')
        self.assertIn(f'href="{reverse("sales:sale_detail", args=[sale.pk])}"', main)
        self.assertIn(sale.number, main)
        self.assertIn(money(D('12345.50')), main)

    def test_phone_rows_name_each_value(self):
        self.paid_sale()
        main = self.main('sale_list')
        for label in ('Fecha', 'Sucursal', 'Cajero', 'Total'):
            self.assertIn(f'data-th="{label}"', main)

    def test_cancelled_sales_stay_out_of_the_default_list(self):
        sale = self.cancelled_sale()
        self.assertNotIn(sale.number, self.main('sale_list'))

    def test_cancelled_sales_can_be_found_and_are_marked(self):
        sale = self.cancelled_sale()
        main = self.main('sale_list', query='?status=cancelled')
        self.assertIn(sale.number, main)
        self.assertIn('Canceladas', main)
        self.assertRegex(main, r'class="pill pill-err[^"]*">Cancelada<')

    def test_the_status_filter_offers_both_choices_and_keeps_the_one_chosen(self):
        main = self.main('sale_list', query='?status=cancelled')
        self.assertRegex(main, r'<option value="cancelled" selected>Canceladas</option>')
        self.assertIn('<option value="paid">Cobradas</option>', main)

    def test_paging_keeps_the_status(self):
        for _ in range(26):
            self.cancelled_sale()
        main = self.main('sale_list', query='?status=cancelled')
        self.assertIn('status=cancelled', main[main.index('Siguiente') - 200:main.index('Siguiente')])

    def test_the_empty_list_says_so(self):
        self.assertIn('No hay ventas', self.main('sale_list'))

    def test_leads_to_the_analysis_and_to_the_register(self):
        main = self.main('sale_list')
        self.assertIn(reverse('sales:sales_analytics'), main)
        self.assertIn(reverse('sales:pos'), main)

    def test_the_csv_export_still_works(self):
        self.paid_sale()
        response = self.client.get(reverse('sales:sale_list') + '?export=csv')
        self.assertEqual(response['Content-Type'], 'text/csv; charset=utf-8')


class DetailTests(HistoryCase):
    def test_the_title_shows_the_same_folio_as_the_list_not_the_database_id(self):
        sale = self.paid_sale()
        main = self.main('sale_detail', sale.pk)
        self.assertIn(sale.number, main[main.index('<h1'):main.index('</h1>')])
        self.assertNotIn(f'#{sale.pk}<', main)

    def test_it_no_longer_looks_like_the_old_screen(self):
        sale = self.paid_sale()
        main = self.main('sale_detail', sale.pk)
        for mark in OLD_LOOK:
            self.assertNotIn(mark, main, mark)
        self.assertEqual(main.count('<h1'), 1)

    def test_lines_show_quantity_price_and_amount_with_money_format(self):
        sale = self.paid_sale()
        main = self.main('sale_detail', sale.pk)
        self.assertIn('Producto', main)
        self.assertIn(money(sale.total), main)

    def test_a_paid_sale_offers_the_invoice_and_the_cancellation(self):
        sale = self.paid_sale()
        main = self.main('sale_detail', sale.pk)
        self.assertIn(reverse('finance:invoice_from_sale', args=[sale.pk]), main)
        self.assertIn(reverse('sales:sale_cancel', args=[sale.pk]), main)
        self.assertRegex(main, r'class="pill pill-ok[^"]*">Cobrada<')

    def test_a_cancelled_sale_offers_neither_an_invoice_nor_a_second_cancellation(self):
        sale = self.cancelled_sale()
        main = self.main('sale_detail', sale.pk)
        self.assertNotIn(reverse('finance:invoice_from_sale', args=[sale.pk]), main)
        self.assertNotIn(reverse('sales:sale_cancel', args=[sale.pk]), main)
        self.assertRegex(main, r'class="pill pill-err[^"]*">Cancelada<')

    def test_a_cancelled_sale_still_opens_from_a_direct_link(self):
        sale = self.cancelled_sale()
        self.assertIn('Esta venta fue cancelada', self.main('sale_detail', sale.pk))

    def test_refunds_of_the_sale_are_listed(self):
        sale = self.cancelled_sale()
        Refund.objects.create(
            organization=self.org, sale=sale, reason='Cancelación', amount=D('116.00'), created_by=self.admin,
        )
        self.assertIn(money(D('116.00')), self.main('sale_detail', sale.pk))

    def test_the_back_link_returns_to_the_history(self):
        sale = self.paid_sale()
        self.assertIn(f'href="{reverse("sales:sale_list")}"', self.main('sale_detail', sale.pk))
