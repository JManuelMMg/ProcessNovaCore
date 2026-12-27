"""El Inicio y el menú de la maqueta aprobada: pendientes, cifras comparadas, gráficas y grupos."""
import re
from datetime import timedelta
from decimal import Decimal as D

from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from apps.finance.models import Expense, Income, Invoice
from apps.inventory.models import Product, PurchaseOrder, Stock, Supplier
from apps.sales.models import Sale
from apps.users.testing import TenantTestCase


class HomeCase(TenantTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()  # El tablero guarda parte de su contexto 5 minutos.

    def get(self):
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 200)
        return response

    def main(self):
        html = re.sub(r'\s+', ' ', self.get().content.decode())
        return html[html.index('<main'):html.index('</main>')]

    def sale_on(self, days_ago, total):
        sale = self.paid_sale()
        Sale.objects.filter(pk=sale.pk).update(
            total=D(total), created_at=timezone.now() - timedelta(days=days_ago))
        return sale

    def order(self, number, status, **extra):
        supplier, _ = Supplier.objects.get_or_create(organization=self.org, name='Proveedor')
        return PurchaseOrder.objects.create(
            organization=self.org, branch=self.branch, supplier=supplier, number=number,
            status=status, date=timezone.localdate(), total=D('100'), **extra)


class ComparisonTests(HomeCase):
    def test_today_is_compared_with_the_same_weekday_last_week(self):
        self.sale_on(0, '150')
        self.sale_on(7, '100')
        today = self.get().context['today_vs']
        self.assertEqual((today['revenue_pct'], today['count_diff']), (50, 0))
        self.assertIn('50% más', self.main())

    def test_without_sales_last_week_it_says_so_instead_of_a_percentage(self):
        self.sale_on(0, '150')
        self.assertIsNone(self.get().context['today_vs']['revenue_pct'])
        self.assertIn('Sin ventas ese día', self.main())

    def test_average_ticket_covers_the_last_seven_days(self):
        self.sale_on(0, '100')
        self.sale_on(1, '200')
        self.sale_on(8, '90')
        ticket = self.get().context['ticket']
        self.assertEqual((ticket['now'], ticket['diff']), (D('150'), D('60')))


class ChartTests(HomeCase):
    def test_seven_days_against_the_seven_before(self):
        self.sale_on(0, '200')
        self.sale_on(7, '100')
        days = self.get().context['chart']
        self.assertEqual(len(days), 7)
        self.assertEqual((days[-1]['now'], days[-1]['before']), (D('200'), D('100')))
        self.assertEqual((days[-1]['now_h'], days[-1]['before_h']), (100, 50))
        self.assertEqual((days[0]['now_h'], days[0]['before_h']), (0, 0))

    def test_the_chart_is_drawn_and_has_a_table_with_the_same_numbers(self):
        self.sale_on(0, '200')
        main = self.main()
        self.assertEqual(main.count('<rect class="bar-now" x='), 7)
        self.assertEqual(main.count('<rect class="bar-before" x='), 7)
        self.assertRegex(main, r'<details.*<table.*\$200\.00.*</details>')

    def test_without_any_sales_there_is_no_empty_chart(self):
        main = self.main()
        self.assertNotIn('<rect class="bar-now" x=', main)
        self.assertIn('Todavía no hay ventas', main)


class PendingTests(HomeCase):
    def test_nothing_pending_says_so(self):
        self.assertIn('Nada pendiente', self.main())

    def test_out_of_stock_is_urgent_and_leads_to_the_list(self):
        self.stock.quantity = 0
        self.stock.save()
        main = self.main()
        self.assertIn('Urgente', main)
        self.assertIn('1 producto agotado', main)
        self.assertIn(reverse('inventory:low_stock_alerts'), main)

    def test_low_but_not_empty_is_not_urgent(self):
        self.stock.min_quantity = 20
        self.stock.save()
        main = self.main()
        self.assertIn('1 producto por acabarse', main)
        self.assertNotIn('Urgente', main)

    def test_the_empty_ones_come_first_and_the_rest_are_counted_apart(self):
        self.stock.min_quantity = 20  # «Producto»: poco, pero hay.
        self.stock.save()
        empty = Product.objects.create(organization=self.org, name='Zanahoria', price=D('10'))
        Stock.objects.create(organization=self.org, product=empty, branch=self.branch,
                             quantity=0, min_quantity=5)
        main = self.main()
        self.assertIn('1 producto agotado y 1 más por acabarse', main)
        self.assertLess(main.index('Zanahoria (0'), main.index('Producto (10'))

    def test_orders_on_the_way_and_unpaid_purchases(self):
        self.order('C-1', 'sent')
        self.order('C-2', 'received')
        self.order('C-3', 'received', paid_on=timezone.localdate())
        self.order('C-4', 'received', cancelled_at=timezone.now())
        main = self.main()
        self.assertIn('1 pedido por recibir', main)
        self.assertIn('1 compra por pagar', main)

    def test_invoices_without_stamp(self):
        Invoice.objects.create(
            organization=self.org, customer=self.customer, number='F-1',
            date=timezone.localdate(), due_date=timezone.localdate())
        main = self.main()
        self.assertIn('1 factura sin timbrar', main)
        self.assertIn(reverse('finance:invoice_list'), main)

    def test_an_employee_does_not_see_money_matters(self):
        self.order('C-1', 'received')
        self.get()  # El administrador deja su contexto en caché.
        self.client.force_login(self.make_user('cajero', 'employee'))
        main = self.main()
        self.assertNotIn('por pagar', main)
        self.assertNotIn('sin timbrar', main)
        self.assertNotIn('Quedó', main)
        self.assertIn('Vendido este mes', main)


class LeftThisMonthTests(HomeCase):
    def test_what_is_left_is_what_came_in_minus_what_went_out(self):
        today = timezone.localdate()
        Income.objects.create(organization=self.org, branch=self.branch, type='other',
                              amount=D('500'), description='x', date=today)
        Expense.objects.create(organization=self.org, branch=self.branch, category='other',
                               amount=D('200'), description='y', date=today)
        money = self.get().context['money']
        self.assertEqual((money['entered'], money['spent'], money['left']), (D('500'), D('200'), D('300')))
        self.assertIn('Quedó este mes', self.main())


class MenuTests(HomeCase):
    def sidebar(self):
        html = self.get().content.decode()
        start = html.index('id="sidebar-links"')
        return html[start:html.index('id="bottom-bar"')]

    def test_the_admin_sees_every_section_grouped(self):
        side = self.sidebar()
        for text in ('Inicio', 'Vender', 'Productos', 'Dinero', 'Personas', 'Configuración',
                     'Usuarios y permisos', 'Empleados', 'Envíos', 'Giros del negocio'):
            self.assertIn(text, side)
        for name in ('dashboard', 'sales:pos', 'purchases:list', 'hr:employee_list',
                     'users:branch_list', 'users:business_types'):
            self.assertIn(f'href="{reverse(name)}"', side)

    def test_an_employee_gets_no_empty_group_headings(self):
        self.client.force_login(self.make_user('cajero', 'employee'))
        side = self.sidebar()
        for heading in ('Dinero', 'Personas'):
            self.assertNotIn(f'>{heading}<', side)

    def test_home_is_marked_as_current(self):
        self.assertRegex(self.sidebar(),
                         r'<a[^>]*href="%s"[^>]*aria-current="page"' % reverse('dashboard'))

    def test_the_register_keeps_a_narrow_bar_to_leave_room_for_the_sale(self):
        def nav(name):
            html = self.client.get(reverse(name)).content.decode()
            return re.search(r'<nav id="rail"[^>]*>', html).group(0)

        self.assertIn('rail-full', nav('dashboard'))
        self.assertNotIn('rail-full', nav('sales:pos'))


class SectionTabsTests(TenantTestCase):
    """Las pestañas de cada sección llevan a todo lo que no está en el menú lateral."""

    def test_human_resources_and_logistics_reach_every_screen(self):
        self.client.force_login(self.make_user('jefa', 'admin_central'))
        for page, targets in (
            ('hr:employee_list', ('hr:department_list', 'hr:hr_analytics', 'hr:permissions')),
            ('logistics:shipment_list', ('logistics:route_list', 'logistics:carrier_list',
                                         'logistics:logistics_analytics', 'logistics:order_list')),
        ):
            html = self.client.get(reverse(page)).content.decode()
            for target in targets:
                self.assertIn(f'href="{reverse(target)}" class="tab"', html, target)
