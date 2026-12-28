"""Botón «Instalar app»: sus reglas (node) y dónde aparece."""
import shutil
import subprocess
from unittest import skipUnless

from django.conf import settings
from django.test import SimpleTestCase
from django.urls import reverse

from apps.users.testing import TenantTestCase

needs_node = skipUnless(shutil.which('node'), 'node no está instalado')


@needs_node
class InstallNodeTests(SimpleTestCase):
    def test_node_suite_passes(self):
        result = subprocess.run(
            ['node', '--test', 'tests/js/pn_install.test.js'],
            cwd=settings.BASE_DIR, capture_output=True, text=True, encoding='utf-8', timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class InstallButtonTests(TenantTestCase):
    def test_signed_in_pages_offer_it_hidden_in_sidebar_and_phone_menu(self):
        self.client.force_login(self.make_user('cajero', role='employee'))
        html = self.client.get(reverse('user_profile')).content.decode()

        self.assertEqual(html.count('data-install hidden'), 2)
        self.assertIn('id="install-help"', html)
        self.assertIn('js/pn-install', html)
        self.assertIn('id="i-download"', html)

    def test_public_pages_do_not_offer_it(self):
        self.client.logout()
        html = self.client.get(reverse('login')).content.decode()

        self.assertNotIn('data-install', html)
        self.assertNotIn('js/pn-install', html)
