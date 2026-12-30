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

    def test_each_figure_says_what_it_is(self):
        self.paid_sale()
        main = self.main()
        for title in ('Vendido hoy', 'Ventas de hoy', 'Ticket promedio', 'Quedó este mes'):
            self.assertIn(title, main)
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
        self.assertIn('Nada pendiente', main)
        self.assertNotIn('Alerta', main)

    def test_a_branch_user_does_not_get_the_totals_the_admin_just_cached(self):
        other = Branch.objects.create(organization=self.org, name='Norte')
        self.low('Jabón', '1', '5', branch=other)
        self.low('Escoba', '1', '5')
        self.assertEqual(self.client.get(reverse('dashboard')).context['low_stock'], 2)  # Queda en caché.
        self.client.force_login(self.make_user('cajero', 'employee'))
        self.assertEqual(self.client.get(reverse('dashboard')).context['low_stock'], 1)


class SalesGoalTests(DashboardCase):
    def post(self, value):
        return self.client.post(reverse('sales_goal'), {'goal': value}, follow=True)

    def test_the_central_admin_sets_it_and_sees_how_far_they_are(self):
        self.paid_sale()  # 100 de 400
        self.post('400')
        self.org.refresh_from_db()
        self.assertEqual(self.org.monthly_sales_goal, D('400'))
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.context['goal']['pct'], 25)
        self.assertEqual(sum(on for _, on in response.context['goal']['segments']), 3)

    def test_empty_removes_it_and_rubbish_is_refused(self):
        self.post('400')
        for bad in ('-5', 'abc', '0'):
            self.post(bad)
            self.org.refresh_from_db()
            self.assertEqual(self.org.monthly_sales_goal, D('400'), bad)
        self.post('')
        self.org.refresh_from_db()
        self.assertIsNone(self.org.monthly_sales_goal)
        self.assertIn('Meta del mes', self.main())

    def test_past_the_goal_the_gauge_stays_full(self):
        self.paid_sale()
        self.post('50')
        goal = self.client.get(reverse('dashboard')).context['goal']
        self.assertEqual((goal['pct'], sum(on for _, on in goal['segments'])), (200, len(goal['segments'])))

    def test_other_roles_neither_see_nor_change_it(self):
        self.post('400')
        self.client.force_login(self.make_user('cajero', 'employee'))
        self.assertNotIn('Meta del mes', self.main())
        self.post('1')
        self.org.refresh_from_db()
        self.assertEqual(self.org.monthly_sales_goal, D('400'))


class LatestSalesTests(DashboardCase):
    def test_lists_the_last_sales_and_the_month_by_branch(self):
        sale = self.paid_sale()
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(list(response.context['latest_sales']), [sale])
        self.assertEqual(response.context['by_branch'], [{'name': 'Matriz', 'total': D('100'), 'pct': 100}])
        self.assertIn(reverse('sales:sale_detail', args=[sale.pk]), self.main())
        self.assertIn(f'>{sale.number}</a>', self.main())

    def test_a_branch_user_does_not_see_other_branches(self):
        sale = self.paid_sale()
        other = Branch.objects.create(organization=self.org, name='Norte')
        type(sale).objects.filter(pk=sale.pk).update(branch=other)
        self.client.force_login(self.make_user('encargado', 'branch_manager'))
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(list(response.context['latest_sales']), [])
        self.assertEqual(response.context['by_branch'], [])


class MenuBadgeTests(DashboardCase):
    def test_the_menu_counts_what_is_running_out(self):
        self.low('Jabón', '1', '5')
        html = self.client.get(reverse('inventory:product_list')).content.decode()
        self.assertRegex(html, r'Inventario\s*<span class="badge-count">1</span>')
