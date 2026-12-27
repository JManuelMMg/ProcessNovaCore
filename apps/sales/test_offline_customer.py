import json
from decimal import Decimal

from django.urls import reverse

from apps.crm.models import Customer
from apps.users.testing import TenantTestCase

from .models import Sale


class OfflineCustomerTests(TenantTestCase):
    """La venta cobrada sin red conserva su cliente al sincronizarse."""

    def sync(self, **extra):
        sale = {'offline_id': 'offline_1', 'branch_id': self.branch.id, 'payment_method': 'cash',
                'amount_paid': 500, 'items': [{'product_id': self.product.id, 'quantity': 1}], **extra}
        response = self.client.post(reverse('sales:api_sync_offline'), json.dumps({'sales': [sale]}),
                                    content_type='application/json')
        return response.json()['results'][0]

    def test_a_chosen_customer_is_kept(self):
        self.assertTrue(self.sync(customer_id=str(self.customer.pk))['success'])
        self.assertEqual(Sale.objects.get().customer, self.customer)

    def test_a_new_customer_is_created_once_even_if_the_sale_is_resent(self):
        for _ in range(2):
            self.sync(new_customer={'name': 'Doña Mari', 'phone': '7221112233'})
        self.assertEqual(Sale.objects.get().customer.name, 'Doña Mari')
        self.assertEqual(Customer.objects.filter(name='Doña Mari').count(), 1)

    def test_a_customer_that_no_longer_exists_does_not_lose_the_sale(self):
        self.assertTrue(self.sync(customer_id='999999')['success'])
        sale = Sale.objects.get()
        self.assertIsNone(sale.customer)
        self.assertIn('Cliente no registrado', sale.notes)


class OfflineTicketDataTests(TenantTestCase):
    """La caja guarda el encabezado del ticket para imprimirlo sin red."""

    def header(self):
        response = self.client.get(reverse('sales:pos'))
        return response.context['ticket_header']

    def test_it_follows_the_business_design(self):
        self.org.name, self.org.rfc = 'Mi Tienda', 'XAXX010101000'
        self.org.ticket_settings = {'header_message': 'Hola', 'footer_message': 'Adiós', 'show_rfc': False, 'paper': '58'}
        self.org.save()
        header = self.header()
        self.assertEqual((header['name'], header['footer'], header['paper']), ('Mi Tienda', 'Adiós', '58'))
        self.assertIn('Hola', header['lines'])
        self.assertIn('Sucursal Matriz', header['lines'])
        self.assertNotIn('RFC XAXX010101000', header['lines'])
