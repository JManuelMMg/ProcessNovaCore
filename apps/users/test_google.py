"""Entrar con Google y completar un perfil corto. Google se simula: no se sale a internet."""
import base64
import io
import json
import time
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from django.test import override_settings
from django.urls import reverse

from apps.users.models import Branch, Membership, Organization, User
from apps.users.testing import TenantTestCase

CLIENT = 'cliente-de-prueba.apps.googleusercontent.com'


def jwt(claims):
    body = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip('=')
    return f'x.{body}.y'


@override_settings(GOOGLE_CLIENT_ID=CLIENT, GOOGLE_CLIENT_SECRET='secreto-de-prueba')
class GoogleTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        self.client.logout()

    def start(self):
        response = self.client.get(reverse('google_start'))
        return parse_qs(urlsplit(response['Location']).query)

    def google_returns(self, state=None, **claims):
        """Recorre la ida y la vuelta; `claims` cambia lo que Google afirma de la persona."""
        query = self.start()
        claims = {
            'iss': 'https://accounts.google.com', 'aud': CLIENT, 'exp': time.time() + 300,
            'nonce': query['nonce'][0], 'email': 'nueva@example.test', 'email_verified': True,
            'given_name': 'Nora', 'family_name': 'Vega', **claims,
        }
        answer = io.BytesIO(json.dumps({'id_token': jwt(claims)}).encode())
        with mock.patch('apps.users.google.urlopen', return_value=answer):
            return self.client.get(reverse('google_callback'),
                                   {'code': 'abc', 'state': state or query['state'][0]})

    def signed_in(self):
        return self.client.session.get('_auth_user_id')

    def complete(self, **fields):
        data = {'organization_name': 'Abarrotes Nora', 'business_types': ['abarrotes'], 'acepta': 'on', **fields}
        return self.client.post(reverse('google_complete'), data)

    def test_start_sends_to_google_asking_for_name_and_email(self):
        response = self.client.get(reverse('google_start'))
        url = urlsplit(response['Location'])
        query = parse_qs(url.query)
        self.assertEqual(url.netloc, 'accounts.google.com')
        self.assertEqual(query['client_id'], [CLIENT])
        self.assertEqual(query['scope'], ['openid email profile'])
        self.assertTrue(query['redirect_uri'][0].endswith(reverse('google_callback')))
        # La sesión es «Strict» en producción: la ida y vuelta necesita su propia galleta «Lax».
        self.assertEqual(response.cookies['pn_google']['samesite'], 'Lax')

    def test_a_known_email_goes_straight_in(self):
        user = User.objects.create_user(username='nora', email='Nueva@example.test', password='x-1234567890')
        response = self.google_returns()
        self.assertEqual(self.signed_in(), str(user.pk))
        self.assertContains(response, reverse('dashboard'))

    def test_a_new_email_is_asked_for_a_short_profile(self):
        response = self.google_returns()
        self.assertContains(response, reverse('google_complete'))
        self.assertIsNone(self.signed_in())
        self.assertFalse(User.objects.filter(email='nueva@example.test').exists())
        self.assertContains(self.client.get(reverse('google_complete')), 'nueva@example.test')

    def test_the_short_profile_creates_the_store_without_fiscal_data(self):
        self.google_returns()
        self.assertRedirects(self.complete(), reverse('dashboard'), fetch_redirect_response=False)
        user = User.objects.get(email='nueva@example.test')
        org = Membership.objects.get(user=user, role='admin_central').organization
        self.assertEqual((org.name, org.rfc, org.razon_social, org.business_types),
                         ('Abarrotes Nora', None, '', ['abarrotes']))
        self.assertTrue(Branch.objects.filter(organization=org, is_main=True).exists())
        self.assertEqual((user.first_name, user.last_name), ('Nora', 'Vega'))
        self.assertFalse(user.has_usable_password())
        self.assertIsNotNone(user.email_verified_at)
        self.assertTrue(org.subscription)
        self.assertEqual(self.signed_in(), str(user.pk))

    def test_two_stores_without_rfc_can_coexist(self):
        for email in ('una@example.test', 'otra@example.test'):
            self.client.logout()
            self.google_returns(email=email)
            self.complete()
        self.assertEqual(Organization.objects.filter(rfc__isnull=True).count(), 2)

    def test_the_terms_must_be_accepted(self):
        self.google_returns()
        response = self.complete(acepta='')
        self.assertIn('acepta', response.context['form'].errors)
        self.assertFalse(User.objects.filter(email='nueva@example.test').exists())

    def test_the_profile_cannot_be_filled_without_passing_through_google(self):
        self.assertRedirects(self.complete(), reverse('register'), fetch_redirect_response=False)
        self.client.cookies['pn_google_new'] = 'inventada'
        self.assertRedirects(self.complete(), reverse('register'), fetch_redirect_response=False)

    def test_bad_answers_from_google_do_not_sign_anyone_in(self):
        User.objects.create_user(username='nora', email='nueva@example.test', password='x-1234567890')
        for name, kwargs in {
            'estado ajeno': {'state': 'otro'}, 'otra aplicación': {'aud': 'otra'},
            'correo sin verificar': {'email_verified': False}, 'vencida': {'exp': 1},
            'otro emisor': {'iss': 'https://example.test'}, 'otro intento': {'nonce': 'otro'},
        }.items():
            with self.subTest(name):
                response = self.google_returns(**kwargs)
                self.assertIsNone(self.signed_in())
                self.assertContains(response, reverse('login'))

    def test_support_accounts_and_repeated_emails_need_their_password(self):
        User.objects.create_superuser(username='soporte', email='jefa@example.test', password='x-1234567890')
        for username in ('a', 'b'):
            User.objects.create_user(username=username, email='doble@example.test', password='x-1234567890')
        for email in ('jefa@example.test', 'doble@example.test'):
            self.google_returns(email=email)
            self.assertIsNone(self.signed_in())

    def test_the_button_shows_only_when_google_is_configured(self):
        for name in ('login', 'register'):
            self.assertContains(self.client.get(reverse(name)), reverse('google_start'))
        with override_settings(GOOGLE_CLIENT_ID=''):
            self.assertNotContains(self.client.get(reverse('login')), 'Continuar con Google')
            self.assertEqual(self.client.get(reverse('google_start')).status_code, 404)


class FiscalDataTests(TenantTestCase):
    def test_the_owner_can_fill_the_fiscal_data_later(self):
        Organization.objects.filter(pk=self.org.pk).update(rfc=None, razon_social='')
        url = reverse('users:fiscal_data')
        self.assertContains(self.client.get(url), 'Datos fiscales')
        self.client.post(url, {'rfc': 'vega800101ab1', 'razon_social': 'Nora Vega',
                               'regimen_fiscal': '612', 'codigo_postal': '50640'})
        self.org.refresh_from_db()
        self.assertEqual(self.org.rfc, 'VEGA800101AB1')
        self.assertEqual(self.org.razon_social, 'Nora Vega')

    def test_an_rfc_already_used_is_refused_and_empty_stays_empty(self):
        Organization.objects.create(name='Otra', rfc='OTRA800101AB1', razon_social='Otra', regimen_fiscal='612')
        url = reverse('users:fiscal_data')
        response = self.client.post(url, {'rfc': 'OTRA800101AB1'})
        self.assertIn('rfc', response.context['form'].errors)
        self.client.post(url, {'rfc': ''})
        self.org.refresh_from_db()
        self.assertIsNone(self.org.rfc)

class InvoiceWithoutFiscalDataTests(TenantTestCase):
    def test_invoicing_asks_for_the_fiscal_data_first(self):
        Organization.objects.filter(pk=self.org.pk).update(rfc=None, razon_social='')
        sale = self.paid_sale()
        response = self.client.post(reverse('finance:invoice_from_sale', args=[sale.pk]),
                                    {'customer': self.customer.pk})
        self.assertRedirects(response, reverse('users:fiscal_data'), fetch_redirect_response=False)
        self.assertFalse(sale.invoices.exists())
