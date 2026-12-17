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
