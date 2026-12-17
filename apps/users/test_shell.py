"""Armazón del rediseño: parciales (íconos, logo, esqueletos, presentación) y la plantilla base."""
from django.template.loader import render_to_string

from apps.users.testing import TenantTestCase


class PartialsTests(TenantTestCase):
    def test_sprite_has_every_icon_the_shell_uses(self):
        html = render_to_string('partials/icons.html')
        for name in ('cart', 'receipt', 'box', 'users', 'chart', 'more', 'home', 'user', 'logout',
                     'people', 'truck', 'spark', 'mail', 'building', 'team'):
            self.assertIn(f'id="i-{name}"', html)

    def test_logo_has_twelve_drawn_paths_and_real_text(self):
        html = render_to_string('partials/logo_mark.html', {'animate': True, 'variant': 'light'})
        self.assertEqual(html.count('pathLength="1"'), 12)      # 2 mitades del hexágono + 10 circuitos
        self.assertIn('logo-draw', html)
        self.assertIn('logo-on-light', html)
        for text in ('Process', 'NovaCore', 'AxtarGet Development'):
            self.assertIn(text, html)

    def test_logo_only_animates_when_asked(self):
        still = render_to_string('partials/logo_mark.html', {'animate': False, 'variant': 'dark'})
        self.assertIn('logo-on-dark', still)
        self.assertNotIn(' go"', still)
        moving = render_to_string('partials/logo_mark.html', {'animate': True, 'variant': 'dark'})
        self.assertIn(' go"', moving)

    def test_skeleton_templates_cover_every_kind(self):
        html = render_to_string('partials/skeletons.html')
        for kind in ('generico', 'lista', 'tabla', 'formulario', 'detalle', 'tablero', 'caja'):
            self.assertIn(f'data-skeleton="{kind}"', html)

    def test_skeletons_carry_no_text(self):
        # Son formas vacías: ningún texto que un lector de pantalla tenga que leer.
        import re
        html = render_to_string('partials/skeletons.html')
        inner = re.sub(r'<[^>]+>', '', html)
        self.assertEqual(inner.strip(), '')

    def test_intro_is_hidden_until_script_shows_it(self):
        html = render_to_string('partials/intro.html')
        self.assertIn('id="pn-intro"', html)
        self.assertIn('hidden', html)
        self.assertIn('aria-hidden="true"', html)
