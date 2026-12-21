"""La pantalla de análisis de ventas: lo que vendió el negocio en el mes."""
from django.urls import reverse

from apps.finance.templatetags.money import money
from apps.users.testing import TenantTestCase


class SalesAnalyticsPageTests(TenantTestCase):
    def page(self):
        response = self.client.get(reverse('sales:sales_analytics'))
        self.assertEqual(response.status_code, 200)
        return response

    def test_without_sales_it_opens_and_says_so(self):
        response = self.page()
        self.assertContains(response, 'Todavía no hay ventas')

    def test_shows_the_totals_of_paid_sales(self):
        sale = self.paid_sale()
        response = self.page()
        self.assertContains(response, money(sale.total))
        self.assertNotContains(response, 'Todavía no hay ventas')

    def test_names_the_best_selling_products(self):
        self.paid_sale()
        self.assertContains(self.page(), 'Producto')

    def test_shows_sales_by_branch(self):
        self.paid_sale()
        self.assertContains(self.page(), 'Matriz')

    def test_cancelled_sales_do_not_count(self):
        sale = self.paid_sale()
        sale.status = 'cancelled'
        sale.save()
        self.assertContains(self.page(), 'Todavía no hay ventas')

    def test_a_cashier_cannot_open_it(self):
        self.client.force_login(self.make_user('cajero', 'employee'))
        response = self.client.get(reverse('sales:sales_analytics'))
        self.assertIn(response.status_code, (302, 403))
