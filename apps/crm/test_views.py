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
        self.assertRegex(self.get('crm:customer_list').content.decode(),
                         r'Sin venir<span[^>]*> \(1\)</span>')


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


class GoneListTests(CrmViewsCase):
    PHONE = '722 555 0101'

    def test_gone_list_threshold_and_order(self):
        for name, days in (('Antiguo', 45), ('Reciente', 20), ('Medio', 40)):
            self.sale(self.person(name, self.PHONE), days=days)
        names = lambda **q: [row.customer.name for row in self.get('crm:gone_list', **q).context['cards']]
        self.assertEqual(names(), ['Antiguo', 'Medio'])
        self.assertEqual(names(dias=15), ['Antiguo', 'Medio', 'Reciente'])
        self.assertEqual(names(dias=60), [])
        self.assertEqual(names(dias='abc'), ['Antiguo', 'Medio'])
        self.assertEqual(names(dias=99), ['Antiguo', 'Medio'])
        self.assertIn('Nadie lleva tanto sin venir', self.get('crm:gone_list', dias=60).content.decode())

    def test_gone_card_without_phone_has_no_whatsapp_button(self):
        a = self.person('Marcos')
        self.sale(a, days=40)
        html = self.get('crm:gone_list').content.decode()
        self.assertIn('No tiene celular', html)
        self.assertIn(reverse('crm:customer_edit', args=[a.pk]), html)
        self.assertNotIn('data-wa-form', html)

    def test_gone_card_builds_the_whatsapp_link_from_the_phone(self):
        self.sale(self.person('Carmen', self.PHONE), days=40)
        html = self.get('crm:gone_list').content.decode()
        self.assertIn('data-wa-base="https://wa.me/527225550101?text="', html)
        self.assertIn('Hola Carmen, te saludamos de Org.', html)

    def test_gone_card_escapes_names(self):
        self.sale(self.person('Tienda <b>"Pepe"</b>', self.PHONE), days=40)
        html = self.get('crm:gone_list').content.decode()
        self.assertNotIn('<b>"Pepe"</b>', html)
        self.assertIn('Hola Tienda &lt;b&gt;&quot;Pepe&quot;&lt;/b&gt;', html)

    def test_gone_card_summary_needs_amounts(self):
        a = self.person('Carmen', self.PHONE)
        self.sale(a, days=40, total='120.50')
        self.assertIn('120.50', self.get('crm:gone_list').content.decode())
        self.login_as('employee')
        html = self.get('crm:gone_list').content.decode()
        self.assertIn('Carmen', html)
        self.assertNotIn('120.50', html)
        self.assertNotIn('Compró', html)

    def test_gone_card_without_recent_purchases_says_so(self):
        self.sale(self.person('Antigua', self.PHONE), days=120)
        html = self.get('crm:gone_list', dias=60).content.decode()
        self.assertIn('No compró en los últimos 90 días', html)

    def ajax_post(self, customer, **data):
        return self.client.post(reverse('crm:customer_whatsapp', args=[customer.pk]), data,
                                HTTP_X_REQUESTED_WITH='fetch')

    def test_whatsapp_records_note_and_hides_for_seven_days(self):
        a = self.person('Carmen', self.PHONE)
        self.sale(a, days=40)
        response = self.ajax_post(a, message='Hola')
        self.assertEqual((response.status_code, response.json()), (200, {'ok': True}))
        note = Interaction.objects.get(customer=a)
        self.assertEqual((note.type, note.created_by, note.notes),
                         ('whatsapp', self.admin, 'Se le escribió desde «Sin venir».'))
        self.assertEqual(self.get('crm:gone_list').context['cards'], [])
        self.assertNotIn('Sin venir<span data-gone-count="1"', self.get('crm:customer_list').content.decode())

    def test_whatsapp_without_ajax_redirects_to_wa_me_with_the_message(self):
        a = self.person('Carmen', self.PHONE)
        response = self.client.post(reverse('crm:customer_whatsapp', args=[a.pk]), {'message': 'Hola & más'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], 'https://wa.me/527225550101?text=Hola%20%26%20m%C3%A1s')
        self.assertEqual(Interaction.objects.filter(customer=a).count(), 1)

    def test_whatsapp_double_post_makes_one_note(self):
        a = self.person('Carmen', self.PHONE)
        self.ajax_post(a)
        self.ajax_post(a)
        self.assertEqual(Interaction.objects.filter(customer=a, type='whatsapp').count(), 1)

    def test_whatsapp_without_a_valid_phone_is_rejected(self):
        a = self.person('Marcos', '123')
        response = self.ajax_post(a)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Interaction.objects.count(), 0)

    def test_whatsapp_other_org_is_404_and_get_is_not_allowed(self):
        foreign = Organization.objects.create(name='Otra', rfc='XAXX010101001', razon_social='O',
                                              regimen_fiscal='601', codigo_postal='01000')
        alien = Customer.objects.create(organization=foreign, name='Ajeno', phone=self.PHONE)
        self.assertEqual(self.ajax_post(alien).status_code, 404)
        self.assertEqual(Interaction.objects.count(), 0)
        mine = self.person('Carmen', self.PHONE)
        self.assertEqual(self.client.get(reverse('crm:customer_whatsapp', args=[mine.pk])).status_code, 405)

    def test_whatsapp_requires_login(self):
        a = self.person('Carmen', self.PHONE)
        self.client.logout()
        response = self.ajax_post(a)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Interaction.objects.count(), 0)

    def test_branch_filter_is_kept_between_tabs(self):
        a = self.person('Carmen', self.PHONE)
        self.sale(a, days=40, branch=self.other)
        html = self.get('crm:gone_list', sucursal=self.other.pk).content.decode()
        self.assertIn(f'{reverse("crm:customer_list")}?sucursal={self.other.pk}', html)
        self.assertIn('Carmen', html)


class SegmentTests(CrmViewsCase):
    def test_segment_create_and_list_totals(self):
        response = self.client.post(reverse('crm:segment_list'),
                                    {'name': 'Mayoreo', 'description': 'Compran por caja'})
        self.assertRedirects(response, reverse('crm:segment_list'))
        seg = Segment.objects.get(name='Mayoreo')
        self.assertEqual((seg.organization, seg.description), (self.org, 'Compran por caja'))
        self.sale(self.person('A', segment=seg), total='70')
        self.sale(self.person('B'), total='30')
        data = {row['segment']: row for row in self.get('crm:segment_list').context['table']}
        self.assertEqual((data[seg]['customers'], data[seg]['spent']), (1, Decimal('70')))
        self.assertEqual((data[None]['customers'], data[None]['spent']), (2, Decimal('30')))

    def test_segment_name_required_and_unique_per_org(self):
        Segment.objects.create(organization=self.org, name='Mayoreo')
        for name in ('', '  ', 'mayoreo'):
            response = self.client.post(reverse('crm:segment_list'), {'name': name})
            self.assertEqual(response.status_code, 200, name)
            self.assertTrue(response.context['form'].errors, name)
        self.assertEqual(Segment.objects.count(), 1)
        foreign = Organization.objects.create(name='Otra', rfc='XAXX010101001', razon_social='O',
                                              regimen_fiscal='601', codigo_postal='01000')
        Segment.objects.create(organization=foreign, name='Frecuentes')
        self.client.post(reverse('crm:segment_list'), {'name': 'Frecuentes'})
        self.assertEqual(Segment.objects.filter(organization=self.org, name='Frecuentes').count(), 1)

    def test_segment_link_filters_the_list(self):
        seg = Segment.objects.create(organization=self.org, name='Mayoreo')
        html = self.get('crm:segment_list').content.decode()
        self.assertIn(f'{reverse("crm:customer_list")}?segmento={seg.pk}', html)
        self.assertIn(f'{reverse("crm:customer_list")}?segmento=sin', html)

    def test_employee_segments_show_no_money_and_can_still_create(self):
        seg = Segment.objects.create(organization=self.org, name='Mayoreo')
        self.sale(self.person('A', segment=seg), total='70.00')
        self.login_as('employee')
        html = self.get('crm:segment_list').content.decode()
        self.assertIn('Mayoreo', html)
        self.assertNotIn('70.00', html)
        self.assertNotIn('Comprado en 90 días', html)
        self.client.post(reverse('crm:segment_list'), {'name': 'Frecuentes'})
        self.assertTrue(Segment.objects.filter(name='Frecuentes').exists())

    def test_segment_names_are_escaped(self):
        Segment.objects.create(organization=self.org, name='<i>x</i>')
        html = self.get('crm:segment_list').content.decode()
        self.assertNotIn('<i>x</i>', html)
