"""La pantalla de existencias bajas: qué productos pide reabastecer."""
from decimal import Decimal as D

from django.urls import reverse

from apps.users.testing import TenantTestCase

from .models import Product, Stock


class LowStockPageTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        self.soap = Product.objects.create(
            organization=self.org, name='Jabón de barra', price=D('20'), base_unit='pza',
        )
        Stock.objects.create(
            organization=self.org, product=self.soap, branch=self.branch,
            quantity=D('2'), min_quantity=D('5'),
        )

    def page(self):
        response = self.client.get(reverse('inventory:low_stock_alerts'))
        self.assertEqual(response.status_code, 200)
        return response

    def test_lists_only_products_at_or_below_their_minimum(self):
        response = self.page()
        self.assertContains(response, 'Jabón de barra')
        self.assertNotContains(response, 'Producto</a>')  # El de 10 con mínimo 1 no aparece.

    def test_row_shows_how_much_is_left_with_its_unit_and_the_minimum(self):
        html = ' '.join(self.page().content.decode().split())
        self.assertIn('2 pza', html)
        self.assertIn('Mínimo', html)
        self.assertIn('5 pza', html)

    def test_row_names_the_branch(self):
        self.assertContains(self.page(), 'Matriz')

    def test_offers_to_restock_each_product(self):
        self.assertContains(self.page(), f'{reverse("inventory:stock_intake")}?product={self.soap.pk}')

    def test_nothing_low_says_so(self):
        Stock.objects.filter(product=self.soap).update(quantity=D('50'))
        response = self.page()
        self.assertContains(response, 'Nada por reabastecer')
        self.assertNotContains(response, 'Jabón de barra')

    def test_the_stock_tab_stays_marked_on_this_page(self):
        html = ' '.join(self.page().content.decode().split())
        self.assertRegex(html, r'<a href="[^"]*" class="tab"[^>]*aria-current="page">Existencias</a>')

    def test_the_stock_page_leads_here(self):
        response = self.client.get(reverse('inventory:stock_list'))
        self.assertContains(response, reverse('inventory:low_stock_alerts'))
