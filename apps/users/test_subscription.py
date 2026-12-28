"""Cancelación de la suscripción desde el sistema (LFPC, art. 76 BIS, fracción IX)."""
from datetime import timedelta
from unittest import mock

from django.core import mail
from django.urls import reverse
from django.utils import timezone

from .models import AuditLog, Organization
from .testing import TenantTestCase

URL_NAME = 'users:subscription'
MARK = 'Cancelación de suscripción'


class SubscriptionCancelTests(TenantTestCase):
    def cancel(self, **data):
        return self.client.post(reverse(URL_NAME), {'confirmar': 'on', **data},
                                HTTP_USER_AGENT='prueba', follow=True)

    def records(self):
        return AuditLog.objects.filter(model_name=MARK)

    def test_admin_sees_the_button(self):
        response = self.client.get(reverse(URL_NAME))

        self.assertContains(response, 'Cancelar suscripción')
        self.assertFalse(self.records().exists())

    def test_cancel_records_who_when_and_organization(self):
        response = self.cancel()

        record = self.records().get()
        self.assertEqual((record.user, record.organization), (self.admin, self.org))
        self.assertEqual((record.request_method, record.user_agent), ('POST', 'prueba'))
        self.assertIsNotNone(record.created_at)
        self.assertRedirects(response, reverse(URL_NAME))
        self.assertContains(response, 'Cancelación registrada')
        self.assertContains(response, f'Folio {record.pk}')

    def test_team_is_told_by_email(self):
        self.cancel()

        message = mail.outbox[0]
        self.assertEqual(message.to, ['contactoisfaj@gmail.com'])
        self.assertEqual(message.reply_to, ['admin@example.test'])
        for text in ('Org', 'XAXX010101000', 'admin@example.test', f'Folio: {self.records().get().pk}'):
            self.assertIn(text, message.body)
        self.assertTrue(self.records().get().changes['aviso_enviado'])

    def test_mail_failure_keeps_the_cancellation_and_says_so(self):
        for failure in ({'side_effect': OSError('sin red')}, {'return_value': 0}):
            with self.subTest(failure=failure):
                self.records().delete()
                with mock.patch('django.core.mail.EmailMessage.send', **failure):
                    response = self.cancel()

                self.assertFalse(self.records().get().changes['aviso_enviado'])
                self.assertContains(response, 'no pudimos avisar')
                self.assertContains(response, 'mailto:contactoisfaj@gmail.com')

    def test_nothing_is_deleted_or_blocked(self):
        self.cancel()

        self.org.refresh_from_db()
        self.assertTrue(self.org.is_active)
        self.assertEqual(self.stock_quantity(), 10)
        self.assertEqual(self.client.get(reverse('sales:pos')).status_code, 200)

    def test_without_confirmation_nothing_happens(self):
        response = self.client.post(reverse(URL_NAME))

        self.assertContains(response, 'Marca la casilla')
        self.assertFalse(self.records().exists())
        self.assertEqual(mail.outbox, [])

    def test_sending_twice_records_and_mails_once(self):
        self.cancel()
        response = self.cancel()

        self.assertEqual(self.records().count(), 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertNotContains(response, 'name="confirmar"')

    def test_can_cancel_again_after_a_day(self):
        """Quien vuelve a contratar no puede quedarse sin botón."""
        self.cancel()
        self.records().update(created_at=timezone.now() - timedelta(hours=25))

        self.assertContains(self.client.get(reverse(URL_NAME)), 'name="confirmar"')
        self.cancel()

        self.assertEqual(self.records().count(), 2)

    def test_other_roles_cannot_see_or_cancel(self):
        for role in ('branch_manager', 'employee'):
            with self.subTest(role=role):
                self.client.force_login(self.make_user(role, role))

                for response in (self.client.get(reverse(URL_NAME)),
                                 self.client.post(reverse(URL_NAME), {'confirmar': 'on'})):
                    self.assertRedirects(response, reverse('dashboard'), fetch_redirect_response=False)
        self.assertFalse(self.records().exists())
        self.assertEqual(mail.outbox, [])

    def test_anonymous_goes_to_login(self):
        self.client.logout()

        response = self.client.post(reverse(URL_NAME), {'confirmar': 'on'})

        self.assertIn('/login', response.url)
        self.assertFalse(self.records().exists())

    def test_another_organization_does_not_see_it(self):
        other = Organization.objects.create(name='Otra', rfc='XEXX010101000', razon_social='Otra SA',
                                            regimen_fiscal='601', codigo_postal='01000')
        AuditLog.objects.create(organization=other, model_name=MARK)

        response = self.client.get(reverse(URL_NAME))

        self.assertContains(response, 'name="confirmar"')

    def test_terms_describe_the_button(self):
        response = self.client.get(reverse('terms'))

        self.assertContains(response, 'Configuración → Suscripción')
