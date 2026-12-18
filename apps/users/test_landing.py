"""La landing pública carga sin errores de consola y muestra el mapa."""
import re

from django.test import SimpleTestCase
from django.urls import reverse

# Cadenas y comentarios, para que 'rgba(' o 'translateY(' no cuenten como llamadas.
JS_NOISE = r"//[^\n]*|/\*.*?\*/|'(?:\\.|[^'\\\n])*'|\"(?:\\.|[^\"\\\n])*\"|`(?:\\.|[^`\\])*`"
JS_DEFINITIONS = (
    r'\b(?:function|class|const|let|var)\s+([A-Za-z_$][\w$]*)',
    r'(?m)^\s*([A-Za-z_$][\w$]*)\s*\([^()]*\)\s*\{',  # métodos de clase
)
JS_KEYWORDS = {'if', 'for', 'while', 'switch', 'catch', 'function'}
JS_BROWSER = {
    'setTimeout', 'setInterval', 'clearInterval', 'requestAnimationFrame',
    'parseInt', 'parseFloat', 'Set', 'IntersectionObserver',
}


def csp_directives(response):
    header = response['Content-Security-Policy']
    return {name: sources.split() for name, _, sources in (d.partition(' ') for d in header.split('; '))}


class LandingTests(SimpleTestCase):
    def setUp(self):
        self.response = self.client.get(reverse('landing'))
        self.assertEqual(self.response.status_code, 200)
        self.html = self.response.content.decode()

    def test_la_csp_permite_el_mapa(self):
        csp = csp_directives(self.response)
        allowed = csp.get('frame-src', csp['default-src'])
        iframes = re.findall(r'<iframe[^>]*\ssrc="([^"]+)"', self.html)
        self.assertTrue(iframes, 'la landing ya no tiene el mapa')
        for src in iframes:
            self.assertIn(src.split('?')[0], allowed)

    def test_el_permiso_del_mapa_no_alcanza_otras_paginas(self):
        other = self.client.get(reverse('empresa'))
        self.assertNotIn('google.com', other['Content-Security-Policy'])

    def test_los_scripts_no_llaman_funciones_inexistentes(self):
        js = '\n'.join(re.findall(r'<script>(.*?)</script>', self.html, re.S))
        js = re.sub(JS_NOISE, ' ', js, flags=re.S)
        defined = {name for pattern in JS_DEFINITIONS for name in re.findall(pattern, js)}
        called = set(re.findall(r'(?<![.\w$])([A-Za-z_$][\w$]*)\s*\(', js))
        self.assertIn('initScrollAnimations', called, 'no se leyeron los scripts')
        self.assertEqual(called - defined - JS_KEYWORDS - JS_BROWSER, set())
