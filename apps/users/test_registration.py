import re
from unittest import mock

from django.contrib.messages import get_messages
from django.urls import reverse

from apps.inventory.models import Category
from apps.inventory.profiles import PROFILES, merge
from apps.users.models import Branch, Membership, Organization, User, AuditLog
from core.views import LEGAL_VERSION
from apps.users.testing import TenantTestCase

RFC = 'LUPA800101AB1'
PASSWORD = 'mostrador-lleno-de-clientes-84'


class RegistrationTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        self.client.logout()

    def data(self, **fields):
        return {
            'organization_name': 'Tienda Lupita', 'rfc': RFC, 'razon_social': 'Lupita SA',
            'regimen_fiscal': '612', 'codigo_postal': '01000', 'branch_name': 'Sucursal Principal',
            'username': 'lupita', 'email': 'lupita@example.test', 'first_name': 'Lupita',
            'last_name': 'Pérez', 'password1': PASSWORD, 'password2': PASSWORD,
            'business_types': ['ferreteria'], 'acepta': 'on', **fields,
        }

    def register(self, **fields):
        return self.client.post(reverse('register'), self.data(**fields))

    def new_org(self):
        return Organization.objects.get(rfc=RFC)

    def assert_nothing_created(self):
        self.assertFalse(Organization.objects.filter(rfc=RFC).exists())
        self.assertFalse(User.objects.filter(username='lupita').exists())
        self.assertFalse(Branch.objects.filter(name='Sucursal Principal').exists())
        self.assertFalse(Membership.objects.filter(user__username='lupita').exists())
        self.assertFalse(Category.objects.exists())

    def test_one_business_type_creates_the_organization_with_its_categories(self):
        response = self.register()

        self.assertRedirects(response, reverse('dashboard'), fetch_redirect_response=False)
        org = self.new_org()
        self.assertEqual(org.business_types, ['ferreteria'])
        self.assertEqual(
            dict(Category.objects.filter(organization=org).values_list('name', 'default_unit')),
            dict(PROFILES['ferreteria'].categories),
        )
        membership = Membership.objects.get(user__username='lupita')
        self.assertEqual((membership.organization, membership.role), (org, 'admin_central'))

    def test_acceptance_of_legal_texts_is_recorded(self):
        self.client.post(reverse('register'), self.data(), HTTP_X_FORWARDED_FOR='basura', HTTP_USER_AGENT='prueba')

        record = AuditLog.objects.get(model_name='Aceptación legal')
        self.assertEqual(record.user.username, 'lupita')
        self.assertEqual(record.organization, self.new_org())
        self.assertIn(LEGAL_VERSION, record.object_repr)
        self.assertEqual(record.user_agent, 'prueba')
        self.assertIsNone(record.ip_address)

    def test_several_business_types_are_saved_in_catalog_order_and_unite_their_categories(self):
        self.register(business_types=['cremeria', 'abarrotes'])

        org = self.new_org()
        self.assertEqual(org.business_types, ['abarrotes', 'cremeria'])
        self.assertEqual(
            Category.objects.filter(organization=org).count(),
            len(merge(['abarrotes', 'cremeria']).categories),
        )

    def test_missing_or_unknown_business_types_are_form_errors_and_create_nothing(self):
        for chosen in ([], ['inventada'], ['ferreteria', 'inventada']):
            with self.subTest(chosen=chosen):
                response = self.register(business_types=chosen)

                self.assertEqual(response.status_code, 200)
                self.assertIn('business_types', response.context['form'].errors)
                self.assert_nothing_created()

    def test_general_next_to_others_is_dropped(self):
        self.register(business_types=['general', 'cremeria'])

        self.assertEqual(self.new_org().business_types, ['cremeria'])

    def test_general_alone_is_valid_and_creates_no_categories(self):
        self.register(business_types=['general'])

        self.assertEqual(self.new_org().business_types, ['general'])
        self.assertFalse(Category.objects.exists())

    def test_repeated_values_are_stored_once(self):
        self.register(business_types=['cremeria', 'cremeria'])

        self.assertEqual(self.new_org().business_types, ['cremeria'])

    def test_failure_applying_profiles_leaves_nothing_behind(self):
        with mock.patch('core.views.apply_profiles', side_effect=RuntimeError('boom')):
            response = self.register()

        self.assertEqual(response.status_code, 200)
        messages = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertTrue(any('Ocurrió un error al crear tu cuenta' in text for text in messages))
        self.assert_nothing_created()

    def test_registered_rfc_creates_nothing_and_keeps_the_warning(self):
        users = User.objects.count()

        response = self.register(rfc=self.org.rfc)

        self.assertEqual(response.status_code, 200)
        messages = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertTrue(any('ya está registrada' in text for text in messages))
        self.assertEqual(Organization.objects.count(), 1)
        self.assertEqual(User.objects.count(), users)
        self.assertFalse(Category.objects.exists())

    def test_form_keeps_its_contract_and_shows_one_chip_per_business_type(self):
        html = self.client.get(reverse('register')).content.decode()

        for name in (
            'organization_name', 'rfc', 'razon_social', 'regimen_fiscal', 'codigo_postal',
            'branch_name', 'username', 'email', 'first_name', 'last_name', 'password1', 'password2',
        ):
            self.assertIn(f'id="id_{name}"', html)
        self.assertIn('csrfmiddlewaretoken', html)
        self.assertIn('Giros de tu negocio', html)
        boxes = re.findall(r'<input type="checkbox" name="business_types"[^>]*>', html)
        self.assertEqual(len(boxes), 12)
        for box in boxes:
            # La ficha es la etiqueta: la casilla queda oculta a la vista, no al teclado.
            self.assertIn('class="sr-only"', box)

    def test_selection_is_kept_after_an_error(self):
        response = self.register(business_types=['cremeria'], password2='otra-cosa-distinta-84')

        html = response.content.decode()
        boxes = {
            value: tag
            for tag, value in re.findall(r'(<input[^>]*name="business_types" value="([a-z_]+)"[^>]*>)', html)
        }
        self.assertIn('checked', boxes['cremeria'])
        self.assertNotIn('checked', boxes['ferreteria'])
