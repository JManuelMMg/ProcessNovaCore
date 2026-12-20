"""Cobrar con cliente: elegido, nuevo o ninguno."""
from apps.crm.models import Customer
from apps.users.models import Organization

from .models import Sale
from .test_cart import CartTestCase


class CheckoutCustomerTests(CartTestCase):
    def setUp(self):
        super().setUp()
        self.add_ok(self.soda)
        self.known = Customer.objects.count()  # el cliente de TenantTestCase

    def assertRejected(self, response):
        self.assertEqual(response.status_code, 400, response.content)
        self.assertTrue(response.json()['error'])

    def sold(self):
        return Sale.objects.get(status='paid')

    def foreign_customer(self):
        foreign = Organization.objects.create(name='Otra', rfc='XAXX010101001', razon_social='O',
                                              regimen_fiscal='601', codigo_postal='01000')
        return Customer.objects.create(organization=foreign, name='Ajeno')

    def test_checkout_with_existing_customer(self):
        ana = Customer.objects.create(organization=self.org, name='Ana')
        response = self.checkout(customer_id=ana.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.sold().customer, ana)
        self.assertEqual(response.json()['customer_id'], ana.pk)

    def test_checkout_without_customer_is_general(self):
        response = self.checkout()
        self.assertEqual(response.status_code, 200, response.content)
        self.assertIsNone(self.sold().customer)
        self.assertIsNone(response.json()['customer_id'])

    def test_checkout_creates_the_new_customer_with_the_sale(self):
        response = self.checkout(new_customer={'name': '  Doña   Lupe ', 'phone': '722 555 0101'})
        self.assertEqual(response.status_code, 200, response.content)
        lupe = Customer.objects.get(name='Doña Lupe')
        self.assertEqual((lupe.organization, lupe.phone), (self.org, '722 555 0101'))
        self.assertEqual(self.sold().customer, lupe)
        self.assertEqual(response.json()['customer_id'], lupe.pk)

    def test_new_customer_may_have_no_phone(self):
        self.assertEqual(self.checkout(new_customer={'name': 'Don Beto', 'phone': ''}).status_code, 200)
        self.assertEqual(Customer.objects.get(name='Don Beto').phone, '')

    def test_new_customer_with_a_known_phone_reuses_that_customer(self):
        ana = Customer.objects.create(organization=self.org, name='Ana', phone='722 555 0101')
        response = self.checkout(new_customer={'name': 'Otro nombre', 'phone': '+52 (722) 555-0101'})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(Customer.objects.count(), self.known + 1)
        self.assertEqual(self.sold().customer, ana)
        self.assertEqual(response.json()['customer_id'], ana.pk)

    def test_new_customer_needs_a_name_and_a_valid_phone(self):
        for new in ({'name': '', 'phone': ''}, {'name': '   '}, {'phone': '7225550101'},
                    {'name': 'Ana', 'phone': '123'}, {'name': 'Ana', 'phone': 'x' * 30},
                    {'name': 'N' * 256, 'phone': ''}, {'name': ['Ana']}, {'name': 'Ana', 'phone': 5}):
            with self.subTest(new=new):
                self.assertRejected(self.checkout(new_customer=new))
        self.assertEqual(Customer.objects.count(), self.known)
        self.assertEqual(Sale.objects.get().status, 'draft')

    def test_new_customer_must_be_an_object(self):
        for new in ('Ana', ['Ana'], 5, True):
            with self.subTest(new=new):
                self.assertRejected(self.checkout(new_customer=new))

    def test_choosing_and_creating_at_once_is_rejected(self):
        ana = Customer.objects.create(organization=self.org, name='Ana')
        response = self.checkout(customer_id=ana.pk, new_customer={'name': 'Beto', 'phone': ''})
        self.assertRejected(response)
        self.assertIn('Elige un cliente o crea uno nuevo, no los dos.', response.json()['error'])
        self.assertEqual(Customer.objects.count(), self.known + 1)

    def test_empty_customer_id_with_new_customer_is_fine(self):
        self.assertEqual(self.checkout(customer_id='', new_customer={'name': 'Beto'}).status_code, 200)

    def test_failed_checkout_creates_no_customer(self):
        response = self.checkout(amount_paid=1, new_customer={'name': 'Beto', 'phone': '7225550101'})
        self.assertRejected(response)
        self.assertEqual(Customer.objects.count(), self.known)
        self.assertEqual(Sale.objects.get().status, 'draft')

    def test_other_org_customer_is_rejected(self):
        alien = self.foreign_customer()
        self.assertRejected(self.checkout(customer_id=alien.pk))
        self.assertEqual(Sale.objects.get().status, 'draft')
        self.assertIsNone(Sale.objects.get().customer)

    def test_second_checkout_does_not_create_a_second_customer(self):
        self.assertEqual(self.checkout(new_customer={'name': 'Beto', 'phone': ''}).status_code, 200)
        self.assertRejected(self.checkout(new_customer={'name': 'Beto', 'phone': ''}))
        self.assertEqual(Customer.objects.filter(name='Beto').count(), 1)

    def test_sale_no_longer_writes_a_note(self):
        self.checkout(new_customer={'name': 'Beto', 'phone': ''})
        self.assertEqual(Customer.objects.get(name='Beto').interactions.count(), 0)


class PosPageCustomerTests(CartTestCase):
    def test_page_no_longer_lists_every_customer(self):
        Customer.objects.create(organization=self.org, name='Cliente Secreto Largo')
        html = self.client.get('/sales/pos/').content.decode()
        self.assertNotIn('Cliente Secreto Largo', html)
        self.assertNotIn('<select id="customer-select"', html)
        self.assertIn('id="customer-box"', html)
        self.assertIn('role="combobox"', html)
        self.assertIn('/crm/api/customers/search/', html)

    def test_customer_script_loads_before_the_page_script(self):
        html = self.client.get('/sales/pos/').content.decode()
        self.assertLess(html.index('/static/js/pos-customer.js'), html.index('async function checkout()'))
