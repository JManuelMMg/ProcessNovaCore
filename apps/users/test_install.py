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


class DownloadPageTests(TenantTestCase):
    def test_anyone_sees_the_steps_and_the_install_button(self):
        self.client.logout()
        response = self.client.get(reverse('download'))
        html = response.content.decode()

        self.assertEqual(response.status_code, 200)
        for text in ('Computadora', 'Android', 'iPhone', 'data-install hidden', 'js/pn-install', 'rel="manifest"'):
            self.assertIn(text, html)

    def test_it_offers_the_windows_installer_and_the_apk(self):
        html = self.client.get(reverse('download')).content.decode()

        for name, start in (('ProcessNova.msi', b'\xd0\xcf\x11\xe0'), ('ProcessNova.apk', b'PK\x03\x04')):
            self.assertIn(f'download="{name}"', html)
            with open(settings.BASE_DIR / 'static' / 'downloads' / name, 'rb') as file:
                self.assertEqual(file.read(4), start, name)

    def test_it_is_always_linked_from_the_system_and_the_public_site(self):
        link = f'href="{reverse("download")}"'
        self.assertIn(link, self.client.get(reverse('landing')).content.decode())

        self.client.force_login(self.make_user('cajero', role='employee'))
        html = self.client.get(reverse('user_profile')).content.decode()
        self.assertGreaterEqual(html.count(link), 2)  # barra lateral y menú del celular
