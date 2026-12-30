"""Versión desplegada: las páginas la comparan con /version.json para actualizarse solas."""
import os
import subprocess
import sys

from django.conf import settings
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from apps.users.test_install import needs_node
from apps.users.testing import TenantTestCase


@needs_node
class UpdateNodeTests(SimpleTestCase):
    def test_node_suite_passes(self):
        result = subprocess.run(
            ['node', '--test', 'tests/js/pn_update.test.js'],
            cwd=settings.BASE_DIR, capture_output=True, text=True, encoding='utf-8', timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class AppVersionSettingTests(SimpleTestCase):
    def read(self, **env):
        clean = {k: v for k, v in os.environ.items() if k not in ('APP_VERSION', 'RENDER_GIT_COMMIT')}
        result = subprocess.run(
            [sys.executable, '-c', 'from config import settings; print(settings.APP_VERSION)'],
            cwd=settings.BASE_DIR, env={**clean, **env},
            capture_output=True, text=True, timeout=120, check=True,
        )
        return result.stdout.strip()

    def test_own_variable_first_then_render_then_dev(self):
        self.assertEqual(self.read(APP_VERSION='v7', RENDER_GIT_COMMIT='abc'), 'v7')
        self.assertEqual(self.read(RENDER_GIT_COMMIT='abc'), 'abc')
        self.assertEqual(self.read(), 'dev')


@override_settings(APP_VERSION='abc123')
class VersionTests(TenantTestCase):
    def test_answers_the_deployed_version_without_cache(self):
        self.client.logout()
        response = self.client.get('/version.json')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'version': 'abc123'})
        self.assertIn('no-store', response['Cache-Control'])
        self.assertFalse(response.cookies)

    def test_does_not_renew_nor_close_the_session(self):
        # Aunque llegue la cookie, consultar no cuenta como usar la sesión.
        response = self.client.get('/version.json')

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.cookies)
        self.assertEqual(self.client.get(reverse('user_profile')).status_code, 200)

    def test_pages_carry_their_version(self):
        meta = '<meta name="pn-version" content="abc123">'
        page = self.client.get(reverse('user_profile')).content.decode()
        self.assertIn(meta, page)
        self.assertIn('js/pn-update', page)

        self.client.logout()
        page = self.client.get(reverse('login')).content.decode()
        self.assertIn(meta, page)
        self.assertNotIn('js/pn-update', page)
