"""Registro y contraseñas: lo que se ve, con qué palabras y dónde se muestran los errores."""
from django.contrib.auth.tokens import default_token_generator
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from apps.users.forms import OrganizationRegistrationForm
from apps.users.testing import TenantTestCase

# Marcas del diseño anterior: ninguna pantalla debe conservarlas.
OLD_LOOK = ('shadow-lg', 'hover:bg-brand-700', 'rounded-lg', 'border-gray-300', 'bg-green-100', 'text-gray-900')
PUBLIC_PAGES = (
    'register', 'password_reset', 'password_reset_done', 'password_reset_complete',
    'username_recovery', 'username_recovery_done',
)


class AccessPageCase(TenantTestCase):
    def setUp(self):
        super().setUp()
        self.client.logout()

    def html(self, response):
        return response.content.decode()

    def reset_link(self):
        uid = urlsafe_base64_encode(force_bytes(self.admin.pk))
        token = default_token_generator.make_token(self.admin)
        return reverse('password_reset_confirm', args=[uid, token])


class LookTests(AccessPageCase):
    def test_no_page_keeps_the_old_look(self):
        for name in PUBLIC_PAGES:
            html = self.html(self.client.get(reverse(name)))
            for mark in OLD_LOOK:
                self.assertNotIn(mark, html, f'{name} conserva {mark}')

    def test_each_page_is_one_card_with_one_title(self):
        for name in PUBLIC_PAGES:
            html = self.html(self.client.get(reverse(name)))
            self.assertEqual(html.count('<h1'), 1, name)
            self.assertIn('class="card', html, name)

    def test_the_expired_link_page_offers_a_new_one(self):
        response = self.client.get(reverse('password_reset_confirm', args=['x', 'y']))
        html = self.html(response)
        self.assertContains(response, 'Solicitar nuevo enlace')
        self.assertIn('btn btn-primary', html)
        for mark in OLD_LOOK:
            self.assertNotIn(mark, html)

    def test_the_password_change_page_follows_the_app_look(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('password_change'))
        html = self.html(response)
        main = html[html.index('<main'):html.index('</main>')]  # El riel tiene sus propias clases.
        self.assertEqual(response.status_code, 200)
        for mark in OLD_LOOK:
            self.assertNotIn(mark, main)
        self.assertIn('btn btn-primary', main)
        self.assertContains(response, reverse('user_profile'))

    def test_the_forms_use_the_shared_field_class(self):
        form = OrganizationRegistrationForm()
        for name in ('organization_name', 'rfc', 'username', 'email', 'password1', 'password2'):
            self.assertEqual(form.fields[name].widget.attrs['class'], 'field', name)


class RegisterPageTests(AccessPageCase):
    def test_errors_sit_under_their_field_with_the_field_label(self):
        response = self.client.post(reverse('register'), {})
        html = self.html(response)
        self.assertEqual(response.status_code, 200)
        self.assertIn('role="alert"', html)
        self.assertNotIn('organization_name:', html)  # La lista vieja mostraba el nombre interno.
        self.assertContains(response, 'Revisa los campos marcados.')
        flat = ' '.join(html.split())
        self.assertRegex(flat, r'id="id_rfc"[^>]*>\s*<p class="[^"]*text-err[^"]*" role="alert">')

    def test_asks_for_every_field_with_its_own_label(self):
        html = self.html(self.client.get(reverse('register')))
        for label in ('Nombre comercial', 'RFC', 'Razón social', 'Régimen fiscal', 'Usuario',
                      'Correo electrónico', 'Contraseña', 'Confirmar contraseña'):
            self.assertIn(label, html)

    def test_every_field_is_tied_to_its_label(self):
        html = self.html(self.client.get(reverse('register')))
        for name in ('organization_name', 'rfc', 'username', 'email', 'password1'):
            self.assertIn(f'for="id_{name}"', html)

    def test_links_back_to_login(self):
        self.assertContains(self.client.get(reverse('register')), reverse('login'))


class PasswordFlowTests(AccessPageCase):
    def test_the_reset_form_has_a_labelled_email_field(self):
        html = self.html(self.client.get(reverse('password_reset')))
        self.assertIn('for="id_email"', html)
        self.assertIn('class="field"', html)

    def test_the_reset_link_asks_for_the_new_password_twice(self):
        response = self.client.get(self.reset_link(), follow=True)
        html = self.html(response)
        self.assertEqual(response.status_code, 200)
        self.assertIn('id="id_new_password1"', html)
        self.assertIn('id="id_new_password2"', html)
        self.assertIn('class="field"', html)

    def test_mismatched_passwords_show_the_error_under_the_field(self):
        response = self.client.get(self.reset_link(), follow=True)
        url = response.redirect_chain[-1][0]
        response = self.client.post(url, {'new_password1': 'mostrador-lleno-84', 'new_password2': 'otra-cosa-distinta-12'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'role="alert"')

    def test_username_recovery_shows_an_unknown_email_under_the_field(self):
        response = self.client.post(reverse('username_recovery'), {'email': 'nadie@example.test'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'role="alert"')
        self.assertContains(response, 'No existe ningún usuario')

    def test_password_change_shows_a_wrong_current_password_under_the_field(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse('password_change'), {
            'old_password': 'no-es-esta', 'new_password1': 'mostrador-lleno-84', 'new_password2': 'mostrador-lleno-84',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'role="alert"')
