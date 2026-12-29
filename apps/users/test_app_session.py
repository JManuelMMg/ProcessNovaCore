"""App instalada: la sesión dura 30 días sin uso; en el navegador, como siempre."""
import subprocess
from datetime import timedelta

from django.conf import settings
from django.test import SimpleTestCase
from django.urls import reverse
from django.utils import timezone

from apps.billing.models import READONLY, Subscription
from apps.users.test_install import needs_node
from apps.users.testing import TenantTestCase

DAYS_30 = 2592000


@needs_node
class AppNodeTests(SimpleTestCase):
    def test_node_suite_passes(self):
        result = subprocess.run(
            ['node', '--test', 'tests/js/pn_app.test.js'],
            cwd=settings.BASE_DIR, capture_output=True, text=True, encoding='utf-8', timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class AppSessionTests(TenantTestCase):
    def post(self):
        return self.client.post(reverse('app_session'))

    def test_installed_app_keeps_the_session_30_days(self):
        self.client.force_login(self.make_user('cajero', role='employee'))
        response = self.post()

        self.assertEqual(response.status_code, 204)
        self.assertEqual(self.client.session.get_expiry_age(), DAYS_30)
        self.assertFalse(self.client.session.get_expire_at_browser_close())
        # Las pantallas siguientes renuevan la cookie con el mismo plazo.
        page = self.client.get(reverse('user_profile'))
        self.assertEqual(page.cookies[settings.SESSION_COOKIE_NAME]['max-age'], DAYS_30)

    def test_support_accounts_keep_the_short_session(self):
        for flag in ('is_staff', 'is_superuser'):
            with self.subTest(flag):
                user = self.make_user(flag, role='admin_central')
                setattr(user, flag, True)
                user.save()
                self.client.force_login(user)

                self.assertEqual(self.post().status_code, 204)
                self.assertEqual(self.client.session.get_expiry_age(), settings.SESSION_COOKIE_AGE)
                self.assertTrue(self.client.session.get_expire_at_browser_close())

    def test_needs_login_and_post(self):
        self.assertEqual(self.client.get(reverse('app_session')).status_code, 405)

        self.client.logout()
        response = self.post()
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response.url)

    def test_read_only_accounts_also_keep_it(self):
        subscription = Subscription.objects.create(
            organization=self.org, plan='negocio',
            paid_until=timezone.localdate() - timedelta(days=100))
        self.assertEqual(subscription.status(), READONLY)

        self.assertEqual(self.post().status_code, 204)
        self.assertEqual(self.client.session.get_expiry_age(), DAYS_30)

    def test_only_signed_in_pages_load_the_script(self):
        page = self.client.get(reverse('user_profile'))
        self.assertIn('js/pn-app', page.content.decode())
        # El script saca el token de esta cookie.
        self.assertIn(settings.CSRF_COOKIE_NAME, page.cookies)

        self.client.logout()
        self.assertNotIn('js/pn-app', self.client.get(reverse('login')).content.decode())
