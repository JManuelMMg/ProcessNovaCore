from datetime import date
from decimal import Decimal

from django.contrib import admin
from django.test import RequestFactory
from django.urls import reverse

from apps.users.models import Organization, User
from apps.users.testing import TenantTestCase

from .models import PlanPayment, add_month, paid_until


class PeriodTests(TenantTestCase):
    def test_add_month(self):
        self.assertEqual(add_month(date(2027, 1, 31)), date(2027, 2, 28))
        self.assertEqual(add_month(date(2026, 12, 15)), date(2027, 1, 15))

    def test_paid_until_ignores_unpaid_and_other_business(self):
        self.assertIsNone(paid_until(self.org))
        other = Organization.objects.create(name='Otra', rfc='XBXX010101000', razon_social='O',
                                            regimen_fiscal='601', codigo_postal='01000')
        for org, status in ((self.org, 'pending'), (self.org, 'review'), (other, 'paid')):
            PlanPayment.objects.create(organization=org, plan='basico', amount=Decimal('949'),
                                       status=status, period_end=date(2027, 1, 1))
        self.assertIsNone(paid_until(self.org))

    def test_only_money_received_keeps_a_business_from_being_deleted(self):
        root = User.objects.create_superuser(username='root', email='root@example.test')
        self.client.force_login(root)
        payment = PlanPayment.objects.create(organization=self.org, plan='basico', amount=1)
        url = reverse('admin:users_organization_delete', args=[self.org.pk])
        for status in ('paid', 'review'):
            PlanPayment.objects.filter(pk=payment.pk).update(status=status)
            self.assertEqual(self.client.post(url, {'post': 'yes'}).status_code, 403)
        PlanPayment.objects.filter(pk=payment.pk).update(status='pending')
        self.assertEqual(self.client.post(url, {'post': 'yes'}).status_code, 302)
        self.assertFalse(Organization.objects.filter(pk=self.org.pk).exists())

    def test_support_console_cannot_add_or_change(self):
        model_admin = admin.site._registry[PlanPayment]
        request = RequestFactory().get('/')
        request.user = self.admin
        self.assertFalse(model_admin.has_add_permission(request))
        self.assertFalse(model_admin.has_change_permission(request))
