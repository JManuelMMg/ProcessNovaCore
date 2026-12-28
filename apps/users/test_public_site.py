import re

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse


class PublicSiteTests(SimpleTestCase):
    def test_public_files_and_legal_pages_answer(self):
        for url in ('/robots.txt', '/sitemap.xml', '/favicon.ico', '/privacidad/', '/terminos/', '/empresa/'):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_legal_pages_are_final_and_complete(self):
        for url, required in (
            ('/privacidad/', ('AxtarGet S.A.S.', 'Derechos ARCO', '20 días hábiles', 'Fundamento: artículos 7 y 21 a 34', 'Secretaría Anticorrupción y Buen Gobierno')),
            ('/terminos/', ('AxtarGet S.A.S.', '$299', '$499', '$899', '$199', '$2,500', 'solo lectura', 'PROFECO', 'CFDI', 'Fundamento: artículos 85 y 90')),
        ):
            page = self.client.get(url).content.decode()
            for text in (*required, 'Marco legal y autoridades', 'PROFECO', '800 468 8722'):
                self.assertIn(text, page, url)
            anchors = re.findall(r'href="#(s\d+)"', page)
            self.assertEqual(anchors, re.findall(r'<h2 id="(s\d+)"', page), url)
            self.assertGreater(len(anchors), 10, url)
            for leftover in ('Borrador', 'class="draft"', '[Razón', '[correo', '[Precios', '[Cómo'):
                self.assertNotIn(leftover, page, url)

    def test_unknown_page_uses_our_404(self):
        response = self.client.get('/no-existe/')
        self.assertContains(response, 'No encontramos esa página', status_code=404)

    @override_settings(RATELIMIT_ENABLE=True)
    def test_too_many_password_resets_are_stopped(self):
        cache.clear()
        for _ in range(10):
            self.client.post(reverse('password_reset'), {'email': 'no-es-correo'})
        response = self.client.post(reverse('password_reset'), {'email': 'no-es-correo'})
        self.assertEqual(response.status_code, 429)
        cache.clear()


class SignupPrivacyNoticeTests(TestCase):
    def test_signup_shows_the_short_privacy_notice(self):
        page = self.client.get(reverse('register')).content.decode()
        self.assertIn('AxtarGet S.A.S.', page)
        self.assertIn('Aviso de privacidad simplificado', page)
