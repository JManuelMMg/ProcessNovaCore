import base64
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest import mock

from django.test import Client, override_settings
from django.urls import reverse
from standardwebhooks.webhooks import Webhook

from apps.users.testing import TenantTestCase

from . import pey
from .models import PlanPayment

SECRET = 'whsec_' + base64.b64encode(b'0' * 32).decode()
PAID = {'status': 'PAID', 'amount': 499.0}


@override_settings(PEY_WEBHOOK_SECRET=SECRET)
class PeyWebhookTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        # Como llega pey: sin sesión y sin token CSRF.
        self.client = Client(enforce_csrf_checks=True)
        self.payment = PlanPayment.objects.create(
            organization=self.org, plan='negocio', amount=Decimal('499'), link_id='L1')
        patcher = mock.patch.object(pey, 'get_link', return_value=PAID)
        self.get_link = patcher.start()
        self.addCleanup(patcher.stop)

    def send(self, body=None, secret=SECRET, when=None, **event):
        if body is None:
            body = json.dumps({'type': 'payment_link.status_updated', 'status': 'PAID',
                               'paymentLinkId': 'L1', **event})
        when = when or datetime.now(tz=timezone.utc)
        return self.client.post(reverse('pey_webhook'), data=body, content_type='application/json', headers={
            'webhook-id': 'msg_1',
            'webhook-timestamp': str(int(when.timestamp())),
            'webhook-signature': Webhook(secret).sign('msg_1', when, body),
        })

    def status(self):
        self.payment.refresh_from_db()
        return self.payment.status

    def assert_rejected(self, response):
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.status(), 'pending')
        self.get_link.assert_not_called()

    def test_valid_paid_event_marks_payment(self):
        self.assertEqual(self.send().status_code, 200)
        self.assertEqual(self.status(), 'paid')

    def test_bad_signature_is_400(self):
        self.assert_rejected(self.send(secret='whsec_' + base64.b64encode(b'1' * 32).decode()))

    def test_missing_secret_is_400(self):
        with override_settings(PEY_WEBHOOK_SECRET=''):
            self.assert_rejected(self.send())

    def test_old_timestamp_is_400(self):
        self.assert_rejected(self.send(when=datetime.now(tz=timezone.utc) - timedelta(hours=1)))

    def test_repeated_event_adds_only_one_month(self):
        self.send()
        self.payment.refresh_from_db()
        end = self.payment.period_end
        self.assertEqual(self.send().status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.period_end, end)

    def test_other_type_or_status_is_ignored(self):
        for event in ({'type': 'codi.qr'}, {'status': 'PROCESSING'}):
            self.assertEqual(self.send(**event).status_code, 200)
        self.assertEqual(self.status(), 'pending')

    def test_unknown_link_is_200(self):
        for link in ('OTRO', None, ['L1']):
            with self.subTest(link=link), self.assertLogs('apps.billing.webhook', 'WARNING'):
                self.assertEqual(self.send(paymentLinkId=link).status_code, 200)
        self.assertEqual(self.status(), 'pending')

    def test_pey_down_is_500(self):
        self.get_link.side_effect = pey.PeyError('sin red')
        with self.assertLogs('apps.billing.webhook', 'WARNING'):
            self.assertEqual(self.send().status_code, 500)
        self.assertEqual(self.status(), 'pending')

    def test_pey_says_not_paid_is_500(self):
        self.get_link.return_value = {'status': 'PROCESSING', 'amount': 499.0}
        with self.assertLogs('apps.billing.webhook', 'WARNING'):
            self.assertEqual(self.send().status_code, 500)

    def test_signed_body_that_is_not_an_object_is_200(self):
        self.assertEqual(self.send(body='[1, 2]').status_code, 200)

    def test_get_is_405(self):
        self.assertEqual(self.client.get(reverse('pey_webhook')).status_code, 405)
