"""La portada carga sin errores, muestra el mapa y solo promete lo que existe."""
import re
from pathlib import Path
from unittest.mock import patch

from django.contrib.staticfiles import finders
from django.test import TestCase
from django.urls import reverse

from apps.inventory.profiles import BUSINESS_CHOICES, GENERAL

# Cadenas y comentarios, para que 'rgba(' o 'translateY(' no cuenten como llamadas.
JS_NOISE = r"//[^\n]*|/\*.*?\*/|'(?:\\.|[^'\\\n])*'|\"(?:\\.|[^\"\\\n])*\"|`(?:\\.|[^`\\])*`"
JS_DEFINITIONS = (
    r'\b(?:function|class|const|let|var)\s+([A-Za-z_$][\w$]*)',
    r'(?m)^\s*([A-Za-z_$][\w$]*)\s*\([^()]*\)\s*\{',  # métodos de clase
)
JS_KEYWORDS = {'if', 'for', 'while', 'switch', 'catch', 'function'}
JS_BROWSER = {
    'Number', 'requestAnimationFrame', 'addEventListener', 'matchMedia', 'getComputedStyle', 'parseFloat',
    'IntersectionObserver', 'setInterval', 'clearInterval', 'setTimeout', 'clearTimeout',
}


def csp_directives(response):
    header = response['Content-Security-Policy']
    return {name: sources.split() for name, _, sources in (d.partition(' ') for d in header.split('; '))}


class LandingTests(TestCase):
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
        self.assertRegex(self.html, r'/static/js/pn-inicio(\.[0-9a-f]{12})?\.js')
        js = Path(finders.find('js/pn-inicio.js')).read_text(encoding='utf-8')
        js = re.sub(JS_NOISE, ' ', js, flags=re.S)
        defined = {name for pattern in JS_DEFINITIONS for name in re.findall(pattern, js)}
        called = set(re.findall(r'(?<![.\w$])([A-Za-z_$][\w$]*)\s*\(', js))
        self.assertIn('follow', called, 'no se leyó el script')
        self.assertEqual(called - defined - JS_KEYWORDS - JS_BROWSER, set())

    def test_cada_giro_trae_su_venta_de_ejemplo(self):
        examples = re.findall(r'<li data-product="([^"]*)" data-how="([^"]*)" data-qty="([^"]*)" data-total="([^"]*)">', self.html)
        self.assertEqual(len(examples), len([key for key, _ in BUSINESS_CHOICES if key != GENERAL]))
        for example in examples:
            self.assertTrue(all(example), example)

    def test_nova_acompana_la_pagina(self):
        self.assertIn('id="nova"', self.html)
        self.assertIn('aria-label="Ocultar a Nova"', self.html)
        self.assertGreaterEqual(len(re.findall(r'\sdata-nova="[^"]+"', self.html)), 6)

    def test_los_precios_son_los_del_catalogo(self):
        for text in ('$299', '$499', '$899', '$2,990', '$4,990', '$8,990', '$199', '$399', '$699', '$2,500',
                     'quedan 20'):
            self.assertIn(text, self.html)
        for old in ('$949', '$1,499'):
            self.assertNotIn(old, self.html)

    def test_sin_lugares_no_se_ofrece_el_precio_de_fundador(self):
        with patch('core.views.founder_spots_left', return_value=0):
            html = self.client.get(reverse('landing')).content.decode()
        self.assertNotIn('fundador', html.lower())

    def test_los_giros_son_los_del_registro(self):
        for key, label in BUSINESS_CHOICES:
            if key != GENERAL:
                self.assertIn(label, self.html)

    def test_no_promete_lo_que_no_existe(self):
        for claim in (r'CFDI 4\.0', r'\bGPS\b', r'(?i)chatbot', r'(?i)predictivo', r'\bROI\b', r'\bTIR\b',
                      r'~0', r'\bOdoo\b', r'\bSAP\b', 'María González', 'Carlos Ramírez', 'Ana Martínez',
                      r'(?i)splash',
                      # «Correo» lee una sola cuenta para todas las empresas; reportes: pantallas sin plantilla.
                      r'<h3>Correo</h3>', r'(?i)bandeja', r'(?i)reportes'):
            self.assertIsNone(re.search(claim, self.html), claim)

    def test_lo_pendiente_sale_como_proximamente(self):
        pending = re.findall(r'<p class="soon">(.*?)</p>', self.html, re.S)
        self.assertTrue(pending, 'la portada no marca lo pendiente')
        for text in pending:
            self.assertIn('Próximamente', text)
        rest = re.sub(r'<p class="soon">.*?</p>', '', self.html, flags=re.S).lower()
        for word in ('timbrado',
                     'prospectos', 'oportunidades', 'campañas'):
            self.assertNotIn(word, rest)

    def test_lo_que_ya_existe_no_sale_como_proximamente(self):
        # Compras, proveedores y gastos ya están en el sistema: se anuncian como disponibles.
        soon = ' '.join(re.findall(r'<p class="soon">(.*?)</p>', self.html, re.S)).lower()
        rest = re.sub(r'<p class="soon">.*?</p>', '', self.html, flags=re.S).lower()
        for word in ('proveedores', 'compras', 'gastos'):
            self.assertNotIn(word, soon)
            self.assertIn(word, rest)

    def test_no_carga_nada_de_otros_dominios(self):
        external = re.findall(r'<(?:link|script|img)\b[^>]*?\s(?:href|src)="(https?:[^"]+)"', self.html)
        self.assertEqual(external, [])

    def test_no_hay_formulario_que_no_envie(self):
        self.assertNotIn('<form', self.html)
        self.assertIn('href="https://wa.me/527226842434"', self.html)
        self.assertIn('href="mailto:contactoisfaj@gmail.com"', self.html)

    def test_cada_enlace_llega_a_algo(self):
        ids = set(re.findall(r'\sid="([^"]+)"', self.html))
        self.assertNotIn('href="#"', self.html)
        local = re.findall(r'href="#([^"]+)"', self.html)
        company = self.client.get(reverse('empresa')).content.decode()
        from_company = re.findall(rf'href="{reverse("landing")}#([^"]+)"', company)
        self.assertTrue(local and from_company, 'no se leyeron los enlaces')
        self.assertEqual(set(local + from_company) - ids, set())

    def test_las_imagenes_existen(self):
        sources = re.findall(r'<img[^>]*\ssrc="/static/([^"]+)"', self.html)
        # Con collectstatic el nombre lleva una huella.
        sources = [re.sub(r'\.[0-9a-f]{12}(?=\.\w+$)', '', path) for path in sources]
        self.assertIn('img/portada-caja.webp', sources)
        for path in sources:
            self.assertIsNotNone(finders.find(path), path)
