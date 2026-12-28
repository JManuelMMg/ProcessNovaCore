from decimal import Decimal

from django.contrib import admin
from django.test import RequestFactory
from django.urls import reverse

from apps.users.models import Organization, User
from apps.users.testing import TenantTestCase

from .models import PlanPayment


class PaymentTests(TenantTestCase):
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
