from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.crm import credit
from apps.crm.models import CreditEntry, Customer
from apps.users.models import Branch, Membership, Organization, User

from .models import Subscription


class FiadoEnTienditaTests(TestCase):
    def setUp(self):
        org = Organization.objects.create(name='A', rfc='AAA010101AAA', razon_social='A',
                                          regimen_fiscal='601')
        branch = Branch.objects.create(organization=org, name='Centro', is_main=True)
        user = User.objects.create_user('tendero', password='x')
        Membership.objects.create(user=user, organization=org, role='admin_central', branch=branch)
        Subscription.objects.create(organization=org, plan='tiendita',
                                    paid_until=timezone.localdate() + timedelta(days=10))
        self.customer = Customer.objects.create(organization=org, name='Ana')
        CreditEntry.objects.create(organization=org, customer=self.customer, branch=branch,
                                   kind='charge', amount=Decimal('50'))
        self.client.force_login(user)

    def test_ve_las_deudas_y_cobra_un_abono(self):
        url = reverse('crm:debt_list')
        response = self.client.get(url)
        self.assertContains(response, 'Ana')
        self.assertContains(response, reverse('crm:customer_payment', args=[self.customer.pk]))
        ficha = reverse('crm:customer_detail', args=[self.customer.pk])
        self.assertNotContains(response, f'href="{ficha}"')
        response = self.client.post(reverse('crm:customer_payment', args=[self.customer.pk]),
                                    {'amount': '20', 'method': 'cash'})
        self.assertRedirects(response, url, fetch_redirect_response=False)
        self.assertEqual(credit.balance(self.customer), Decimal('30'))

    def test_el_resto_de_clientes_sigue_cerrado(self):
        for name, args in (('crm:customer_list', []), ('crm:customer_detail', [self.customer.pk])):
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 302, name)
