from datetime import timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from apps.sales.models import Sale
from apps.users.models import Branch, Organization
from apps.users.testing import TenantTestCase

from .models import Customer, Interaction, Segment


class CrmViewsCase(TenantTestCase):
    """Ayudas comunes: clientes, ventas con fecha y usuarios de cada rol."""

    def setUp(self):
        super().setUp()
        self.other = Branch.objects.create(organization=self.org, name='La Loma')
        self.now = timezone.now()

    def person(self, name, phone='', segment=None):
        return Customer.objects.create(organization=self.org, name=name, phone=phone, segment=segment)

    def sale(self, customer, days=0, total='100', branch=None):
        sale = Sale.objects.create(
            organization=self.org, branch=branch or self.branch, customer=customer,
            created_by=self.admin, status='paid', total=Decimal(total),
        )
        Sale.objects.filter(pk=sale.pk).update(created_at=self.now - timedelta(days=days))
        return sale

    def note(self, customer, type_='whatsapp', days=0):
        item = Interaction.objects.create(organization=self.org, customer=customer, type=type_, notes='x')
        Interaction.objects.filter(pk=item.pk).update(created_at=self.now - timedelta(days=days))

    def login_as(self, role):
        user = self.make_user(f'user_{role}', role)
        self.client.force_login(user)
        return user

    def get(self, name, *args, **query):
        return self.client.get(reverse(name, args=args), query)


class CustomerListTests(CrmViewsCase):
    def test_list_shows_search_kpis_and_rows(self):
        a = self.person('Doña Carmen', '722 555 0101')
        b = self.person('Luis')
        self.sale(a, days=2, total='100')
        self.sale(b, days=40, total='50')
        html = self.get('crm:customer_list').content.decode()
        self.assertIn('Busca por nombre o celular', html)
        self.assertIn('Compraron en 30 días', html)
        self.assertIn('1 de 3', html)
        self.assertIn('Doña Carmen', html)
        self.assertIn('$100.00', html)
        self.assertIn('hace 40 días', html)
        self.assertIn('Falta celular', html)
        self.assertIn('Sin compras', html)

    def test_list_search_and_segment_filter(self):
        seg = Segment.objects.create(organization=self.org, name='Mayoreo')
        self.person('José Pérez', '722 555 0101', seg)
        self.person('Ana')
        html = self.get('crm:customer_list', q='jose').content.decode()
        self.assertIn('José Pérez', html)
        self.assertNotIn('>Ana<', html)
        html = self.get('crm:customer_list', segmento='sin').content.decode()
        self.assertIn('Ana', html)
        self.assertNotIn('José Pérez', html)
        html = self.get('crm:customer_list', q='zzz').content.decode()
        self.assertIn('Nadie coincide', html)

    def test_list_caps_rows_at_100(self):
        Customer.objects.bulk_create(
            [Customer(organization=self.org, name=f'Cliente {n:03}') for n in range(105)])
        response = self.get('crm:customer_list')
        self.assertEqual(len(response.context['rows']), 100)
        self.assertIn('Mostrando los primeros 100', response.content.decode())

    def test_list_escapes_names(self):
        self.person('<b>"Pepe"</b>')
        html = self.get('crm:customer_list').content.decode()
        self.assertNotIn('<b>"Pepe"</b>', html)
        self.assertIn('&lt;b&gt;&quot;Pepe&quot;&lt;/b&gt;', html)

    def test_employee_list_has_no_money(self):
        a = self.person('Carmen', '722 555 0101')
        self.sale(a, total='123.45')
        self.login_as('employee')
        html = self.get('crm:customer_list').content.decode()
        self.assertIn('Carmen', html)
        self.assertNotIn('123.45', html)
        self.assertNotIn('Comprado en 90 días', html)

    def test_manager_list_shows_only_own_branch_money(self):
        a = self.person('Carmen')
        self.sale(a, total='111.00', branch=self.branch)
        self.sale(a, total='999.00', branch=self.other)
        self.login_as('branch_manager')
        html = self.get('crm:customer_list').content.decode()
        self.assertIn('$111.00', html)
        self.assertNotIn('999', html)

    def test_branch_select_only_for_admin_and_filters(self):
        a = self.person('Carmen')
        self.person('Luis')
        self.sale(a, branch=self.other)
        html = self.get('crm:customer_list', sucursal=self.other.pk).content.decode()
        self.assertIn('name="sucursal"', html)
        self.assertIn('Carmen', html)
        self.assertNotIn('Luis', html)
        self.login_as('branch_manager')
        self.assertNotIn('name="sucursal"', self.get('crm:customer_list').content.decode())

    def test_other_org_customers_never_listed(self):
        foreign = Organization.objects.create(name='Otra', rfc='XAXX010101001', razon_social='O',
                                              regimen_fiscal='601', codigo_postal='01000')
        Customer.objects.create(organization=foreign, name='Ajeno')
        self.assertNotIn('Ajeno', self.get('crm:customer_list').content.decode())

    def test_list_requires_login(self):
        self.client.logout()
        response = self.get('crm:customer_list')
        self.assertEqual(response.status_code, 302)
        self.assertIn('login', response['Location'])

    def test_tabs_link_to_the_three_sections(self):
        html = self.get('crm:customer_list').content.decode()
        for name in ('crm:customer_list', 'crm:gone_list', 'crm:segment_list'):
            self.assertIn(f'href="{reverse(name)}', html)
        self.assertIn('Nuevo cliente', html)
        for name in ('crm:gone_list', 'crm:segment_list'):
            self.assertEqual(self.get(name).status_code, 200)

    def test_gone_tab_counts_pending_customers(self):
        a = self.person('A')
        self.sale(a, days=40)
        b = self.person('B')
        self.sale(b, days=45)
        self.note(b, days=1)       # ya se le escribió
        self.assertIn('Sin venir (1)', self.get('crm:customer_list').content.decode())


class OldRoutesTests(CrmViewsCase):
    def test_old_routes_redirect_to_customers(self):
        paths = ['leads/', 'leads/new/', 'leads/3/', 'opportunities/', 'opportunities/new/',
                 'campaigns/', 'campaigns/new/', 'interactions/', 'interactions/new/', 'analytics/']
        for path in paths:
            response = self.client.get('/crm/' + path)
            self.assertRedirects(response, reverse('crm:customer_list'), msg_prefix=path)
        response = self.client.get('/crm/segments/new/')
        self.assertRedirects(response, reverse('crm:segment_list'))

    def test_stats_api_is_gone(self):
        self.assertEqual(self.client.get('/crm/api/stats/').status_code, 404)
