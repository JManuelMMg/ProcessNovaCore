from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from django.urls import reverse


class PublicSiteTests(SimpleTestCase):
    def test_public_files_and_legal_pages_answer(self):
        for url in ('/robots.txt', '/sitemap.xml', '/favicon.ico', '/privacidad/', '/terminos/', '/empresa/'):
            self.assertEqual(self.client.get(url).status_code, 200, url)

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
