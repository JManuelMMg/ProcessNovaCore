"""El tablero: lo que se ve al entrar y cómo cuenta lo que falta por reabastecer."""
import re
from decimal import Decimal as D

from django.core.cache import cache
from django.urls import reverse

from apps.inventory.models import Product, Stock
from apps.users.models import Branch
from apps.users.testing import TenantTestCase

OLD_LOOK = ('shadow-md', 'bg-green-600', 'bg-red-600', 'text-gray-800', 'border-l-4', '⚠️', '⭐', '📍', 'rounded-2xl')


class DashboardCase(TenantTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()  # El tablero guarda su contexto 5 minutos por empresa.

    def main(self):
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 200)
        html = re.sub(r'\s+', ' ', response.content.decode())
        return html[html.index('<main'):html.index('</main>')]

    def low(self, name, quantity, minimum, branch=None):
        product = Product.objects.create(organization=self.org, name=name, price=D('10'))
        return Stock.objects.create(
            organization=self.org, product=product, branch=branch or self.branch,
            quantity=D(quantity), min_quantity=D(minimum),
        )


class LookTests(DashboardCase):
    def test_it_no_longer_looks_like_the_old_screen(self):
        self.paid_sale()
        main = self.main()
        for mark in OLD_LOOK:
            self.assertNotIn(mark, main, mark)
        self.assertEqual(main.count('<h1'), 1)

    def test_the_three_periods_are_one_account_not_look_alike_cards(self):
        self.paid_sale()
        main = self.main()
        self.assertRegex(main, r'<dl[^>]*>(?:(?!</dl>).)*Hoy(?:(?!</dl>).)*Esta semana(?:(?!</dl>).)*Este mes')
        self.assertNotIn('uppercase', main)

    def test_greets_the_user_and_names_the_company_and_branch(self):
        main = self.main()
        self.assertIn('Org', main)
        self.assertIn('Matriz', main)

    def test_quick_actions_lead_to_the_register_and_to_a_new_product(self):
        main = self.main()
        self.assertIn(reverse('sales:pos'), main)
        self.assertIn(reverse('inventory:product_create'), main)

    def test_without_sales_the_top_products_say_so(self):
        self.assertIn('Todavía no hay ventas este mes', self.main())

    def test_leads_to_the_analysis_when_the_role_can_see_it(self):
        self.assertIn(reverse('sales:sales_analytics'), self.main())


class LowStockTests(DashboardCase):
    def test_counts_by_each_products_own_minimum_like_the_low_stock_page(self):
        self.low('Jabón', '6', '10')      # Bajo según su mínimo, aunque tenga más de 5.
        self.low('Cemento', '3', '1')     # Tiene poco, pero por encima de su mínimo.
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.context['low_stock'], 1)
        self.assertEqual([s.product.name for s in response.context['low_stock_items']], ['Jabón'])

    def test_a_branch_user_only_counts_their_own_branch(self):
        other = Branch.objects.create(organization=self.org, name='Norte')
        self.low('Jabón', '1', '5', branch=other)
        self.low('Escoba', '1', '5')
        self.client.force_login(self.make_user('cajero', 'employee'))
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.context['low_stock'], 1)

    def test_the_central_admin_counts_every_branch(self):
        other = Branch.objects.create(organization=self.org, name='Norte')
        self.low('Jabón', '1', '5', branch=other)
        self.low('Escoba', '1', '5')
        self.assertEqual(self.client.get(reverse('dashboard')).context['low_stock'], 2)

    def test_the_card_leads_to_the_page_that_lists_exactly_those(self):
        self.low('Jabón', '1', '5')
        self.assertIn(reverse('inventory:low_stock_alerts'), self.main())

    def test_nothing_low_says_so_instead_of_an_alert(self):
        main = self.main()
        self.assertIn('Todo está por encima de su mínimo', main)
        self.assertNotIn('Alerta', main)

    def test_a_branch_user_does_not_get_the_totals_the_admin_just_cached(self):
        other = Branch.objects.create(organization=self.org, name='Norte')
        self.low('Jabón', '1', '5', branch=other)
        self.low('Escoba', '1', '5')
        self.assertEqual(self.client.get(reverse('dashboard')).context['low_stock'], 2)  # Queda en caché.
        self.client.force_login(self.make_user('cajero', 'employee'))
        self.assertEqual(self.client.get(reverse('dashboard')).context['low_stock'], 1)
