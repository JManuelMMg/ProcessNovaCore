"""Armazón del rediseño: parciales (íconos, logo, esqueletos, presentación) y la plantilla base."""
import re
from unittest import mock

from django.contrib import messages
from django.contrib.messages.storage.base import Message
from django.template.loader import render_to_string
from django.test import Client
from django.urls import reverse

from apps.users.testing import TenantTestCase
from core.permissions import MODULE_PERMISSIONS


class PartialsTests(TenantTestCase):
    def test_sprite_has_every_icon_the_shell_uses(self):
        html = render_to_string('partials/icons.html')
        for name in ('cart', 'receipt', 'box', 'users', 'chart', 'more', 'home', 'user', 'logout',
                     'download', 'people', 'truck', 'spark', 'mail', 'building', 'team', 'search', 'chat', 'x'):
            self.assertIn(f'id="i-{name}"', html)

    def test_logo_has_the_emblem_and_real_text(self):
        html = render_to_string('partials/logo_mark.html', {'animate': True, 'variant': 'light'})
        self.assertIn('img/nova.webp', html)
        self.assertIn('logo-draw', html)
        self.assertIn('logo-on-light', html)
        dark = render_to_string('partials/logo_mark.html', {'variant': 'dark'})
        self.assertIn('img/nova-oscuro.webp', dark)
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
        html = render_to_string('partials/skeletons.html')
        inner = re.sub(r'<[^>]+>', '', html)
        self.assertEqual(inner.strip(), '')

    def test_intro_is_hidden_until_script_shows_it(self):
        html = render_to_string('partials/intro.html')
        self.assertIn('id="pn-intro"', html)
        self.assertIn('hidden', html)
        self.assertIn('aria-hidden="true"', html)


LINKS = {   # nombre de ruta -> roles que lo ven (según core.permissions.MODULE_PERMISSIONS)
    'sales:pos': {'admin_central', 'branch_manager', 'employee'},
    'sales:sale_list': {'admin_central', 'branch_manager'},
    'inventory:product_list': {'admin_central', 'branch_manager', 'employee'},
    'crm:customer_list': {'admin_central', 'branch_manager', 'employee'},
    'finance:dashboard': {'admin_central', 'branch_manager'},
    'hr:employee_list': {'admin_central'},
    'logistics:shipment_list': {'admin_central', 'branch_manager', 'employee'},
    'ai_engine:assistant': {'admin_central', 'branch_manager', 'employee'},
    'notifications:inbox': set(),  # el buzón es de la plataforma: ningún rol de empresa lo ve
    'users:user_list': {'admin_central'},
    'users:branch_list': {'admin_central'},
    'users:subscription': {'admin_central'},
}


class ShellTests(TenantTestCase):
    def page(self, name='user_profile', user=None):
        if user is not None:
            self.client.force_login(user)
        response = self.client.get(reverse(name))
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    @staticmethod
    def rail_of(html):
        match = re.search(r'<nav id="rail".*?</nav>', html, re.S)
        assert match, 'la página no trae el riel'
        return match.group(0)

    def test_old_shell_is_gone(self):
        html = self.page()
        for text in ('splash-screen', 'mobile-menu-btn', 'cdn.tailwindcss.com', 'fonts.googleapis.com',
                     'id="sidebar"', '<aside'):
            self.assertNotIn(text, html)
        for needle in ('id="rail"', 'id="pn-bar"', 'id="pn-skeleton"', 'id="pn-intro"',
                       '/static/js/pn-ui.js'):
            self.assertIn(needle, html)

    def test_rail_links_follow_the_role(self):
        for role in ('admin_central', 'branch_manager', 'employee'):
            user = self.make_user(f'user_{role}', role)
            rail = self.rail_of(self.page(user=user))
            for name, roles in LINKS.items():
                href = f'href="{reverse(name)}"'
                if role in roles:
                    self.assertIn(href, rail, f'{role} debería ver {name}')
                else:
                    self.assertNotIn(href, rail, f'{role} no debería ver {name}')

    def test_rail_has_five_main_destinations_and_more_panel(self):
        rail = self.rail_of(self.page())
        main_part, more_part = rail.split('id="more-panel"')
        for label in ('Caja', 'Ventas', 'Inventario', 'Clientes', 'Finanzas'):
            self.assertIn(label, main_part)
        self.assertNotIn('Correo', more_part)
        for text in ('Empleados', 'Envíos', 'Asistente IA', 'Usuarios y permisos', 'Sucursales',
                     'Org', 'Matriz', 'Administrador Central', 'Cerrar sesión'):
            self.assertIn(text, more_part)
        self.assertRegex(more_part, r'<form[^>]*method="post"[^>]*action="/logout/"')
        self.assertIn('csrfmiddlewaretoken', more_part)
        self.assertRegex(rail, r'id="more-button"[^>]*aria-expanded="false"')
        self.assertIn('aria-controls="more-panel"', rail)

    def test_current_destination_is_marked(self):
        rail = self.rail_of(self.page('sales:pos'))
        self.assertRegex(rail, r'<a[^>]*href="/sales/pos/"[^>]*aria-current="page"')
        sales_link = re.search(r'<a[^>]*href="%s"[^>]*>' % re.escape(reverse('sales:sale_list')), rail).group(0)
        self.assertNotIn('aria-current', sales_link)

    def test_section_stays_marked_on_its_inner_pages(self):
        rail = self.rail_of(self.page('sales:sale_list'))
        self.assertRegex(rail, r'<a[^>]*href="%s"[^>]*aria-current="page"' % re.escape(reverse('sales:sale_list')))
        self.assertNotRegex(rail, r'<a[^>]*href="/sales/pos/"[^>]*aria-current')

    def test_logo_links_home_only_with_dashboard_permission(self):
        rail = self.rail_of(self.page())
        self.assertRegex(rail, r'<a[^>]*href="%s"[^>]*>\s*<span class="logo-draw' % re.escape(reverse('dashboard')))
        employee = self.make_user('sin_inicio', 'employee')
        with mock.patch.dict(MODULE_PERMISSIONS, {'dashboard': ['admin_central']}):
            rail = self.rail_of(self.page(user=employee))
        self.assertIn('logo-draw', rail)
        self.assertNotIn('<a', rail.split('logo-draw')[0])
        self.assertNotIn('href=""', rail)

    def test_messages_use_alert_classes(self):
        employee = self.make_user('sin_permiso', 'employee')
        self.client.force_login(employee)
        response = self.client.get(reverse('users:user_list'), follow=True)   # rebota con un aviso de error
        html = response.content.decode()
        self.assertRegex(html, r'class="alert alert-error"[^>]*role="alert"|role="alert"[^>]*class="alert alert-error"')

    def test_message_partial_maps_every_level(self):
        sent = [Message(messages.ERROR, 'Falló'), Message(messages.WARNING, 'Ojo'),
                Message(messages.SUCCESS, 'Listo'), Message(messages.INFO, 'Dato')]
        html = render_to_string('partials/messages.html', {'messages': sent})
        self.assertRegex(html, r'alert alert-error"[^>]*role="alert"[^>]*>\s*Falló')
        self.assertRegex(html, r'alert alert-warning"[^>]*role="alert"[^>]*>\s*Ojo')
        self.assertRegex(html, r'alert alert-success"[^>]*role="status"[^>]*>\s*Listo')
        self.assertRegex(html, r'alert alert-success"[^>]*role="status"[^>]*>\s*Dato')

    def test_every_icon_used_exists_in_the_sprite(self):
        html = self.page('sales:pos')
        used = set(re.findall(r'<use href="#(i-[a-z]+)"', html))
        defined = set(re.findall(r'<symbol id="(i-[a-z]+)"', html))
        self.assertTrue(used)
        self.assertEqual(used - defined, set())

    def test_unauthenticated_pages_have_no_rail_or_intro(self):
        html = Client().get(reverse('login')).content.decode()
        self.assertNotIn('id="rail"', html)
        self.assertNotIn('id="pn-intro"', html)
        self.assertIn('id="pn-bar"', html)

    def test_pages_without_session_keep_a_gutter_around_their_content(self):
        # El armazón viejo envolvía todo en p-4 + max-w-7xl: sin eso, el registro y la
        # recuperación de contraseña quedan con la tarjeta pegada a ambos bordes en el celular.
        for name in ('register', 'password_reset', 'username_recovery'):
            html = Client().get(reverse(name)).content.decode()
            main = re.search(r'<main id="main" class="([^"]*)"', html)
            self.assertIsNotNone(main, name)
            classes = main.group(1).split()
            self.assertIn('p-4', classes, name)
            self.assertIn('max-w-7xl', classes, name)


class LoginPageTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        self.client.logout()

    def test_login_draws_the_logo_and_keeps_the_form_contract(self):
        html = self.client.get(reverse('login')).content.decode()
        self.assertRegex(html, r'class="[^"]*\blogo-draw\b[^"]*\bgo\b')   # el trazado arranca solo
        for needle in ('name="username"', 'id="id_username"', 'name="password"', 'id="id_password"',
                       'name="next"', 'csrfmiddlewaretoken', 'Iniciar sesión',
                       reverse('password_reset'), reverse('username_recovery'), reverse('register')):
            self.assertIn(needle, html)
        self.assertNotIn('id="rail"', html)

    def test_login_uses_the_shared_components(self):
        html = self.client.get(reverse('login')).content.decode()
        self.assertIn('class="field"', html)
        self.assertRegex(html, r'class="btn btn-primary w-full"')
        self.assertRegex(html, r'class="card[^"]*"')

    def test_login_error_is_shown_next_to_the_form(self):
        response = self.client.post(reverse('login'), {'username': 'x', 'password': 'y'})
        self.assertContains(response, 'Tu usuario y contraseña no coinciden')
        self.assertContains(response, 'alert-error')

    def test_login_still_signs_in_and_follows_next(self):
        user = self.make_user('entra', 'employee')
        user.set_password('clave-de-prueba-9')
        user.save()
        response = self.client.post(
            reverse('login'),
            {'username': 'entra', 'password': 'clave-de-prueba-9', 'next': reverse('user_profile')},
        )
        self.assertRedirects(response, reverse('user_profile'))
