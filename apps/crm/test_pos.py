"""Lo que la caja usa de Clientes: la búsqueda de al lado del cobro."""
from django.urls import reverse

from apps.users.models import Organization

from .models import Customer, Segment
from .test_views import CrmViewsCase


class PosSearchTests(CrmViewsCase):
    def search(self, q):
        return self.client.get(reverse('crm:api_customer_search'), {'q': q})

    def names(self, q):
        return [item['name'] for item in self.search(q).json()['customers']]

    def test_search_needs_login(self):
        self.client.logout()
        self.assertEqual(self.search('ana').status_code, 302)

    def test_search_ignores_accents_and_case_and_finds_by_phone_digits(self):
        self.person('José Pérez', '722 555 0101')
        self.person('Ana')
        self.assertEqual(self.names('JOSE'), ['José Pérez'])
        self.assertEqual(self.names('555 01'), ['José Pérez'])
        self.assertEqual(self.names('(722)555'), ['José Pérez'])

    def test_search_needs_two_letters(self):
        self.person('Ana')
        for q in ('', ' ', 'a'):
            self.assertEqual(self.search(q).json(), {'customers': []})

    def test_search_returns_at_most_five_with_the_data_the_cashier_needs(self):
        segment = Segment.objects.create(organization=self.org, name='Mayoreo')
        for index in range(7):
            self.person(f'Vecino {index}', '', segment)
        data = self.search('vecino').json()['customers']
        self.assertEqual(len(data), 5)
        self.assertEqual(sorted(data[0]), ['id', 'last', 'name', 'phone', 'segment'])
        self.assertEqual(data[0]['segment'], 'Mayoreo')

    def test_search_shows_last_purchase_in_words_and_never_money(self):
        a = self.person('Doña Carmen', '722 555 0101')
        self.sale(a, days=3, total='987.65')
        self.person('Nuevo Cliente')
        self.assertEqual(self.search('carmen').json()['customers'][0]['last'], 'hace 3 días')
        self.assertEqual(self.search('nuevo').json()['customers'][0]['last'], 'sin compras')
        self.assertNotIn('987', self.search('carmen').content.decode())

    def test_search_never_returns_another_organization(self):
        foreign = Organization.objects.create(name='Otra', rfc='XAXX010101001', razon_social='O',
                                              regimen_fiscal='601', codigo_postal='01000')
        Customer.objects.create(organization=foreign, name='Ajeno Ana')
        self.person('Ana de aquí')
        self.assertEqual(self.names('ana'), ['Ana de aquí'])

    def test_search_works_for_the_cashier_role_and_with_any_branch(self):
        self.person('Ana')
        self.login_as('employee')
        self.assertEqual(self.names('ana'), ['Ana'])

    def test_search_is_get_only(self):
        self.assertEqual(self.client.post(reverse('crm:api_customer_search'), {'q': 'ana'}).status_code, 405)
