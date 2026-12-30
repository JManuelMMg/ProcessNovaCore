"""App instalada: la sesión dura 30 días sin uso; en el navegador, como siempre."""
import subprocess
from datetime import timedelta

from django.conf import settings
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.sessions.models import Session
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
    def setUp(self):
        super().setUp()
        self.cashier = self.make_user('cajero', role='employee')
        self.cashier.set_password('clave-de-prueba-123')
        self.cashier.save()

    def installed(self):
        self.client.cookies['pn_app'] = '1'

    def page(self):
        return self.client.get(reverse('user_profile'))

    def log_in(self):
        return self.client.post(
            reverse('login'), {'username': 'cajero', 'password': 'clave-de-prueba-123'})

    def assert_long(self):
        self.assertEqual(self.client.session.get_expiry_age(), DAYS_30)
        self.assertFalse(self.client.session.get_expire_at_browser_close())

    def assert_short(self):
        self.assertEqual(self.client.session.get_expiry_age(), settings.SESSION_COOKIE_AGE)
        self.assertTrue(self.client.session.get_expire_at_browser_close())

    def test_logging_in_from_the_installed_app_lasts_30_days(self):
        self.client.logout()
        self.installed()
        response = self.log_in()

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.cookies[settings.SESSION_COOKIE_NAME]['max-age'], DAYS_30)
        self.assert_long()
        # Las pantallas siguientes renuevan la cookie con el mismo plazo.
        self.assertEqual(self.page().cookies[settings.SESSION_COOKIE_NAME]['max-age'], DAYS_30)

    def test_without_the_mark_it_stays_as_in_the_browser(self):
        self.client.logout()
        response = self.log_in()

        self.assertEqual(response.cookies[settings.SESSION_COOKIE_NAME]['max-age'], '')
        self.page()
        self.assert_short()

    def test_a_session_already_open_is_extended(self):
        self.client.force_login(self.cashier)
        self.installed()
        self.page()
        self.assert_long()

    def test_an_overlapping_stale_save_is_repaired_by_the_next_request(self):
        self.client.force_login(self.cashier)
        key = self.client.session.session_key
        # Otra petición leyó la sesión antes de que se alargara y la guarda al final.
        stale = SessionStore(session_key=key)
        stale.get('_auth_user_id')
        self.installed()
        self.page()
        stale.save()
        self.assertEqual(SessionStore(session_key=key).get_expiry_age(), settings.SESSION_COOKIE_AGE)

        response = self.page()

        self.assertEqual(response.cookies[settings.SESSION_COOKIE_NAME]['max-age'], DAYS_30)
        self.assert_long()
        self.assertGreater(
            Session.objects.get(session_key=key).expire_date, timezone.now() + timedelta(days=29))

    def test_support_accounts_never_keep_a_long_session(self):
        self.installed()
        for flag in ('is_staff', 'is_superuser'):
            with self.subTest(flag):
                user = self.make_user(flag, role='admin_central')
                self.client.force_login(user)
                self.page()
                self.assert_long()
                # Si la cuenta pasa a ser de soporte, pierde el plazo largo.
                setattr(user, flag, True)
                user.save()
                self.page()
                self.assert_short()

                self.page()
                self.assert_short()

    def test_read_only_accounts_also_keep_it(self):
        subscription = Subscription.objects.create(
            organization=self.org, plan='negocio',
            paid_until=timezone.localdate() - timedelta(days=100))
        self.assertEqual(subscription.status(), READONLY)

        self.client.logout()
        self.installed()
        self.log_in()
        self.page()
        self.assert_long()

    def test_signed_out_pages_also_load_the_script(self):
        self.assertIn('js/pn-app', self.page().content.decode())
        self.client.logout()
        # Así la marca ya viaja con el formulario de entrada.
        self.assertIn('js/pn-app', self.client.get(reverse('login')).content.decode())
