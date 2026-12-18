import re

from django.contrib.messages import get_messages
from django.test import Client
from django.urls import reverse

from apps.inventory.models import Category
from apps.inventory.profiles import PROFILES, apply_profiles, merge
from apps.users.models import Organization
from apps.users.testing import TenantTestCase


class BusinessTypesScreenTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        self.url = reverse('users:business_types')

    def stored(self, organization=None):
        organization = organization or self.org
        organization.refresh_from_db()
        return organization.business_types

    def save(self, *keys):
        return self.client.post(self.url, {'business_types': list(keys)})

    def messages_of(self, response):
        return ' '.join(str(message) for message in get_messages(response.wsgi_request))

    def boxes(self, html):
        return {
            value: tag
            for tag, value in re.findall(r'(<input[^>]*name="business_types" value="([a-z_]+)"[^>]*>)', html)
        }

    def test_admin_sees_the_current_business_types_checked(self):
        self.org.business_types = ['cremeria']
        self.org.save()

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        boxes = self.boxes(response.content.decode())
        self.assertIn('checked', boxes['cremeria'])
        self.assertNotIn('checked', boxes['ferreteria'])

    def test_adding_a_business_type_creates_missing_categories_and_says_which(self):
        response = self.save('abarrotes', 'cremeria')

        self.assertRedirects(response, self.url, fetch_redirect_response=False)
        self.assertEqual(self.stored(), ['abarrotes', 'cremeria'])
        self.assertEqual(
            Category.objects.filter(organization=self.org).count(),
            len(merge(['abarrotes', 'cremeria']).categories),
        )
        text = self.messages_of(response)
        self.assertIn('Se agregaron', text)
        self.assertIn('Quesos', text)

    def test_one_new_category_is_announced_in_singular(self):
        apply_profiles(self.org, ['cremeria'])
        Category.objects.get(organization=self.org, name='Huevo').delete()

        response = self.save('cremeria')

        self.assertIn('Se agregó 1 categoría: Huevo.', self.messages_of(response))

    def test_saving_again_says_there_are_no_new_categories(self):
        apply_profiles(self.org, ['cremeria'])

        response = self.save('cremeria')

        self.assertIn('No hubo categorías nuevas', self.messages_of(response))

    def test_removing_a_business_type_deletes_nothing(self):
        apply_profiles(self.org, ['cremeria'])

        self.save('abarrotes')

        self.assertEqual(self.stored(), ['abarrotes'])
        for name, _ in PROFILES['cremeria'].categories:
            self.assertTrue(Category.objects.filter(organization=self.org, name=name).exists(), name)
        self.product.refresh_from_db()
        self.assertEqual(self.stock_quantity(), 10)

    def test_empty_or_unknown_selection_is_rejected_and_keeps_the_current_ones(self):
        self.org.business_types = ['farmacia']
        self.org.save()

        for chosen in ([], ['inventada']):
            with self.subTest(chosen=chosen):
                response = self.client.post(self.url, {'business_types': chosen})

                self.assertEqual(response.status_code, 200)
                self.assertIn('business_types', response.context['form'].errors)
                self.assertEqual(self.stored(), ['farmacia'])
                self.assertFalse(Category.objects.exists())

    def test_only_central_admins_can_use_it(self):
        for role in ('branch_manager', 'employee'):
            client = Client()
            client.force_login(self.make_user(role, role))
            for response in (client.get(self.url), client.post(self.url, {'business_types': ['cremeria']})):
                with self.subTest(role=role, method=response.request['REQUEST_METHOD']):
                    self.assertRedirects(response, reverse('dashboard'), fetch_redirect_response=False)
        self.assertEqual(self.stored(), ['general'])
        self.assertFalse(Category.objects.exists())

    def test_a_visitor_without_session_goes_to_login(self):
        response = Client().get(self.url)

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response['Location'])

    def test_cannot_touch_another_organization(self):
        other = Organization.objects.create(
            name='Otra', rfc='XEXX010101000', razon_social='Otra SA',
            regimen_fiscal='601', codigo_postal='01000',
        )

        self.save('cremeria')

        self.assertEqual(self.stored(other), ['general'])
        self.assertFalse(Category.objects.filter(organization=other).exists())

    def test_rail_link_is_only_for_central_admins(self):
        page = reverse('inventory:product_list')
        self.assertIn(f'href="{self.url}"', self.client.get(page).content.decode())

        client = Client()
        client.force_login(self.make_user('empleado', 'employee'))
        self.assertNotIn(f'href="{self.url}"', client.get(page).content.decode())
