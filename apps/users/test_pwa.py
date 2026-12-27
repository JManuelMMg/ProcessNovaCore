import json

from django.conf import settings
from django.test import SimpleTestCase
from PIL import Image


class ManifestTests(SimpleTestCase):
    """La caja instalada en un teléfono: gira con el equipo y trae iconos de su tamaño."""

    def setUp(self):
        self.manifest = json.loads((settings.BASE_DIR / 'static' / 'manifest.json').read_text('utf-8'))

    def test_the_orientation_is_not_forced(self):
        self.assertNotIn('orientation', self.manifest)

    def test_each_icon_exists_with_the_size_it_declares(self):
        found = set()
        for icon in self.manifest['icons']:
            path = settings.BASE_DIR / icon['src'].lstrip('/')
            with Image.open(path) as image:
                self.assertEqual(f'{image.width}x{image.height}', icon['sizes'], icon['src'])
                self.assertEqual(image.format, 'PNG')
            found.add((icon['sizes'], icon['purpose']))
        self.assertLessEqual({('192x192', 'any'), ('512x512', 'any'), ('512x512', 'maskable')}, found)
