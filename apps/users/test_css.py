"""Colores y componentes del rediseño, y que el CSS compilado esté al día.

Sin el CDN de Tailwind, un `static/css/tailwind.css` viejo deja clases sin estilo.
"""
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest import skipUnless

from django.conf import settings
from django.test import SimpleTestCase

CSS = settings.BASE_DIR / 'static' / 'css' / 'tailwind.css'
INPUT = settings.BASE_DIR / 'assets' / 'tailwind.input.css'
CLI_PACKAGE = settings.BASE_DIR / 'node_modules' / '@tailwindcss' / 'cli' / 'package.json'
needs_node = skipUnless(shutil.which('node'), 'node no está instalado')
needs_cli = skipUnless(CLI_PACKAGE.exists(), 'falta npm ci (node_modules/@tailwindcss/cli)')


class TokensTests(SimpleTestCase):
    def test_compiled_css_has_the_new_tokens(self):
        css = CSS.read_text(encoding='utf-8')
        for needle in (
            '--color-brand-600:#0a7d74', '--color-page:#edf2f2', '--color-gray-900:#1d242c',
            '--color-err:#a12622', '.btn-primary', '.alert-error', '.card',
        ):
            self.assertIn(needle, css)


class ReducedMotionTests(SimpleTestCase):
    def reduced_motion_block(self):
        css = CSS.read_text(encoding='utf-8').replace('\r\n', '\n')
        start = css.index('@media (prefers-reduced-motion:reduce){')
        depth, end = 0, start
        for index in range(css.index('{', start), len(css)):
            depth += {'{': 1, '}': -1}.get(css[index], 0)
            if depth == 0:
                end = index
                break
        return css[start:end]

    def test_progress_bar_loses_its_glow_and_smooth_movement(self):
        # La especificación: con «reducir movimiento» la barra no lleva brillo ni movimiento fluido.
        block = self.reduced_motion_block()
        bar = re.search(r'#pn-bar\{([^}]*)\}', block)
        self.assertIsNotNone(bar, 'la barra no está en el bloque de movimiento reducido')
        self.assertIn('transition:none', bar.group(1))
        self.assertIn('box-shadow:none', bar.group(1))

    def test_shimmer_and_logo_drawing_are_switched_off(self):
        block = self.reduced_motion_block()
        for selector in ('.sk', '.logo-draw.go .d', '.logo-draw.go .orb'):
            self.assertIn(selector, block)
        self.assertIn('animation:none', block)


class NoLegacyBlueTests(SimpleTestCase):
    PATTERN = re.compile(r'(?<=[a-z])-(?:blue|indigo)-\d{2,3}\b')

    def test_no_blue_or_indigo_utilities_remain(self):
        # empresa.html es la página de AxtarGet, con su propia marca (fuera del rediseño).
        files = [
            path for path in (settings.BASE_DIR / 'templates').rglob('*.html')
            if path.name != 'empresa.html'
        ]
        files += (settings.BASE_DIR / 'apps').glob('*/forms.py')
        offenders = {
            str(path.relative_to(settings.BASE_DIR)): len(
                self.PATTERN.findall(path.read_text(encoding='utf-8')))
            for path in files
        }
        self.assertEqual({name: n for name, n in offenders.items() if n}, {})


@needs_node
@needs_cli
class CompiledCssIsCurrentTests(SimpleTestCase):
    def test_css_matches_what_the_sources_produce(self):
        package = json.loads(CLI_PACKAGE.read_text(encoding='utf-8'))
        entry = CLI_PACKAGE.parent / package['bin']['tailwindcss']
        with tempfile.TemporaryDirectory() as folder:
            built_path = Path(folder) / 'tailwind.css'
            result = subprocess.run(
                ['node', str(entry), '-i', str(INPUT), '-o', str(built_path), '--minify'],
                cwd=settings.BASE_DIR, capture_output=True, text=True, encoding='utf-8',
                timeout=120,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            built = built_path.read_bytes()
        # Git en Windows puede entregar el archivo con CRLF: el contenido es lo que cuenta.
        self.assertEqual(
            built.replace(b'\r\n', b'\n'), CSS.read_bytes().replace(b'\r\n', b'\n'),
            'Corre npm run build:css y guarda el resultado.',
        )
