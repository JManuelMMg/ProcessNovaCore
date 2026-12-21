"""Avisos: lo que cada persona ve de lo que el sistema registra."""
from django.urls import reverse

from apps.users.models import Branch, Organization
from apps.users.testing import TenantTestCase

from .models import Notification

OLD_LOOK = ('shadow-md', 'text-gray-800', 'rounded-xl', 'Módulo en desarrollo')


class NotificationCase(TenantTestCase):
    def setUp(self):
        super().setUp()
        Notification.objects.all().delete()  # Crear la venta y el stock de base ya dejó avisos.

    def notify(self, title, type='system', organization=None, **extra):
        return Notification.objects.create(
            organization=organization or self.org, type=type, channel='in_app', title=title, message=f'Detalle de {title}', **extra,
        )

    def main(self):
        response = self.client.get(reverse('notifications:notification_list'))
        self.assertEqual(response.status_code, 200)
        html = ' '.join(response.content.decode().split())
        return html[html.index('<main'):html.index('</main>')]

    def north(self):
        return Branch.objects.create(organization=self.org, name='Norte')


class LookTests(NotificationCase):
    def test_without_notices_it_says_so(self):
        self.assertIn('No hay avisos', self.main())

    def test_it_no_longer_looks_like_the_stub(self):
        self.notify('Aviso')
        main = self.main()
        for mark in OLD_LOOK:
            self.assertNotIn(mark, main, mark)
        self.assertEqual(main.count('<h1'), 1)

    def test_shows_title_message_and_kind(self):
        self.notify('Venta creada', type='sale')
        main = self.main()
        self.assertIn('Venta creada', main)
        self.assertIn('Detalle de Venta creada', main)
        self.assertRegex(main, r'class="pill[^"]*">Venta<')

    def test_newest_first(self):
        self.notify('Primero')
        self.notify('Segundo')
        main = self.main()
        self.assertLess(main.index('Segundo'), main.index('Primero'))

    def test_only_a_link_inside_the_app_is_offered(self):
        self.notify('Dentro', link='/sales/1/')
        self.notify('Fuera', link='https://otro.example/phishing')
        self.notify('Script', link='javascript:alert(1)')
        main = self.main()
        self.assertIn('href="/sales/1/"', main)
        self.assertNotIn('otro.example', main)
        self.assertNotIn('javascript:', main)

    def test_pages_of_thirty(self):
        for number in range(31):
            self.notify(f'Aviso {number:02d}')
        response = self.client.get(reverse('notifications:notification_list'))
        self.assertEqual(len(response.context['page_obj']), 30)
        self.assertContains(response, 'Siguiente')


class WhoSeesWhatTests(NotificationCase):
    def test_another_companys_notices_never_show(self):
        other = Organization.objects.create(
            name='Otra', rfc='XEXX010101000', razon_social='Otra SA', regimen_fiscal='601', codigo_postal='01000',
        )
        self.notify('Ajeno', organization=other)
        self.assertNotIn('Ajeno', self.main())

    def test_the_company_admin_sees_every_kind(self):
        for kind in ('sale', 'lead', 'leave_request', 'shipment', 'system'):
            self.notify(f'de {kind}', type=kind)
        main = self.main()
        for kind in ('sale', 'lead', 'leave_request', 'shipment', 'system'):
            self.assertIn(f'de {kind}', main)

    def test_a_cashier_sees_system_notices_and_their_own_but_not_business_ones(self):
        cashier = self.make_user('cajero', 'employee')
        self.notify('Del sistema')
        self.notify('Para ti', user=cashier)
        self.notify('Para otro', user=self.admin)
        self.notify('Una venta', type='sale')
        self.notify('Un permiso', type='leave_request')
        self.notify('Un prospecto', type='lead')
        self.client.force_login(cashier)
        main = self.main()
        self.assertIn('Del sistema', main)
        self.assertIn('Para ti', main)
        for hidden in ('Para otro', 'Una venta', 'Un permiso', 'Un prospecto'):
            self.assertNotIn(hidden, main)

    def test_a_branch_user_sees_low_stock_of_their_own_branch_only(self):
        north = self.north()
        from apps.inventory.models import Stock
        far = Stock.objects.create(organization=self.org, product=self.product, branch=north, quantity=0, min_quantity=5)
        self.notify('Bajo aquí', type='stock_alert', related_type='stock', related_id=self.stock.pk)
        self.notify('Bajo allá', type='stock_alert', related_type='stock', related_id=far.pk)
        self.client.force_login(self.make_user('cajero', 'employee'))
        main = self.main()
        self.assertIn('Bajo aquí', main)
        self.assertNotIn('Bajo allá', main)

    def test_a_branch_manager_sees_sales_of_their_own_branch_only(self):
        from apps.sales.models import Sale
        north = self.north()
        mine = self.paid_sale()
        far = Sale.objects.create(organization=self.org, branch=north, created_by=self.admin)
        self.notify('Venta mía', type='sale', related_type='sale', related_id=mine.pk)
        self.notify('Venta lejana', type='sale', related_type='sale', related_id=far.pk)
        self.client.force_login(self.make_user('encargado', 'branch_manager'))
        main = self.main()
        self.assertIn('Venta mía', main)
        self.assertNotIn('Venta lejana', main)

    def test_the_menu_still_offers_mail_only_to_the_platform_owner(self):
        self.assertNotIn(reverse('notifications:inbox'), self.main())
