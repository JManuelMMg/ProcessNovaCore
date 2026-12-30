"""Enlace verificado entre el sitio y la app de Android (Digital Asset Links)."""
import json

from django.conf import settings
from django.test import SimpleTestCase, override_settings

URL = '/.well-known/assetlinks.json'
PROPIA = ':'.join(['AB'] * 32)
DE_PLAY = ':'.join(['CD'] * 32)


@override_settings(ANDROID_PACKAGE='com.axtarget.processnova')
class AssetLinksTests(SimpleTestCase):
    @override_settings(ANDROID_CERT_SHA256=[])
    def test_without_fingerprints_there_is_nothing_to_verify(self):
        self.assertEqual(self.client.get(URL).status_code, 404)

    @override_settings(ANDROID_CERT_SHA256=[PROPIA, DE_PLAY])
    def test_links_the_app_with_both_fingerprints(self):
        # SimpleTestCase prohíbe la base de datos: Google lo lee sin sesión y sin redirección.
        response = self.client.get(URL)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/json')
        self.assertFalse(response.cookies)
        self.assertEqual(response.json(), [{
            'relation': ['delegate_permission/common.handle_all_urls'],
            'target': {
                'namespace': 'android_app',
                'package_name': 'com.axtarget.processnova',
                'sha256_cert_fingerprints': [PROPIA, DE_PLAY],
            },
        }])


class ApkFingerprintTests(SimpleTestCase):
    def test_the_downloadable_apk_is_linked_without_configuring_anything(self):
        self.assertIn(settings.ANDROID_APK_SHA256, settings.ANDROID_CERT_SHA256)
        self.assertEqual(self.client.get(URL).status_code, 200)


class ManifestIdTests(SimpleTestCase):
    def test_the_installed_app_keeps_a_fixed_identity(self):
        manifest = json.loads((settings.BASE_DIR / 'static' / 'manifest.json').read_text('utf-8'))
        self.assertEqual(manifest['id'], '/sales/pos/')
