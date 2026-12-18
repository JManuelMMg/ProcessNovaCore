"""El buzón de «Correo» es uno solo para toda la plataforma: ninguna empresa debe alcanzarlo."""
from unittest import mock

from django.test import override_settings
from django.urls import reverse

from apps.users.testing import TenantTestCase

MESSAGE = {'to': 'alguien@example.test', 'subject': 'Hola', 'body': 'Prueba'}


@override_settings(EMAIL_HOST_USER='buzon@example.test', EMAIL_HOST_PASSWORD='de-prueba')
class SharedMailboxTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        self.fetch = self.patch('fetch_inbox', return_value=[])
        self.send = self.patch('send_email', return_value=True)

    def patch(self, name, **options):
        patcher = mock.patch(f'apps.notifications.views.{name}', **options)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def assert_shut_out(self, user):
        self.client.force_login(user)
        for response in (
            self.client.get(reverse('notifications:inbox')),
            self.client.get(reverse('notifications:compose')),
            self.client.post(reverse('notifications:compose'), MESSAGE),
        ):
            self.assertRedirects(response, reverse('dashboard'), fetch_redirect_response=False)
        self.fetch.assert_not_called()
        self.send.assert_not_called()

    def test_company_admin_cannot_read_or_send(self):
        self.assert_shut_out(self.admin)

    def test_branch_manager_cannot_read_or_send(self):
        self.assert_shut_out(self.make_user('encargado', 'branch_manager'))

    def test_menu_does_not_offer_mail_to_companies(self):
        response = self.client.get(reverse('notifications:notification_list'))
        self.assertNotContains(response, reverse('notifications:inbox'))

    def test_platform_owner_still_reads_and_sends(self):
        self.admin.is_superuser = True
        self.admin.save()
        self.assertEqual(self.client.get(reverse('notifications:inbox')).status_code, 200)
        self.client.post(reverse('notifications:compose'), MESSAGE)
        self.fetch.assert_called_once()
        self.send.assert_called_once()
        page = self.client.get(reverse('notifications:notification_list'))
        self.assertContains(page, reverse('notifications:inbox'))
