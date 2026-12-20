"""Pruebas de static/js/pn-ui.js (barra, esqueleto, optimista, fetch, presentación) con node."""
import shutil
import subprocess
from unittest import skipUnless

from django.conf import settings
from django.test import SimpleTestCase

needs_node = skipUnless(shutil.which('node'), 'node no está instalado')


@needs_node
class PnUiNodeTests(SimpleTestCase):
    def test_node_suite_passes(self):
        result = subprocess.run(
            ['node', '--test', 'tests/js/pn_ui.test.js'],
            cwd=settings.BASE_DIR, capture_output=True, text=True, encoding='utf-8', timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
