from django.urls import reverse

from apps.inventory.models import Category
from apps.users.models import Organization
from apps.users.testing import TenantTestCase

from .profiles import PROFILES, apply_profiles, merge


class ApplyProfilesTests(TenantTestCase):
    def names(self, organization=None):
        return sorted(
            Category.objects.filter(organization=organization or self.org)
            .values_list('name', flat=True)
        )

    def test_creates_the_profile_categories_with_their_unit(self):
        created = apply_profiles(self.org, ['cremeria'])

        expected = sorted(name for name, _ in PROFILES['cremeria'].categories)
        self.assertEqual(sorted(category.name for category in created), expected)
        self.assertEqual(self.names(), expected)
        self.assertEqual(Category.objects.get(organization=self.org, name='Quesos').default_unit, 'kg')

    def test_second_run_creates_nothing(self):
        apply_profiles(self.org, ['cremeria'])
        before = self.names()

        self.assertEqual(apply_profiles(self.org, ['cremeria']), [])
        self.assertEqual(self.names(), before)

    def test_two_profiles_create_the_union_once(self):
        created = apply_profiles(self.org, ['abarrotes', 'cremeria'])

        expected = sorted(name for name, _ in merge(['abarrotes', 'cremeria']).categories)
        self.assertEqual(sorted(category.name for category in created), expected)
        self.assertEqual(self.names(), expected)

    def test_existing_category_with_other_case_accents_or_spaces_is_kept_as_is(self):
        mine = Category.objects.create(organization=self.org, name='QUESOS', default_unit='pza')
        Category.objects.create(organization=self.org, name='Leche y yogurt ')

        created = apply_profiles(self.org, ['cremeria'])

        names = [category.name for category in created]
        self.assertNotIn('Quesos', names)
        self.assertNotIn('Leche y yogurt', names)
        self.assertEqual(len(self.names()), len(PROFILES['cremeria'].categories))
        mine.refresh_from_db()
        self.assertEqual((mine.name, mine.default_unit), ('QUESOS', 'pza'))

    def test_general_and_unknown_keys_create_nothing(self):
        self.assertEqual(apply_profiles(self.org, ['general']), [])
        self.assertEqual(apply_profiles(self.org, ['inventada']), [])
        self.assertEqual(self.names(), [])

    def test_other_organizations_are_untouched(self):
        other = Organization.objects.create(
            name='Otra', rfc='XEXX010101000', razon_social='Otra SA',
            regimen_fiscal='601', codigo_postal='01000',
        )

        apply_profiles(self.org, ['cremeria'])

        self.assertEqual(self.names(other), [])


class ModelDefaultsTests(TenantTestCase):
    def test_new_organization_is_general_and_the_default_list_is_not_shared(self):
        self.assertEqual(self.org.business_types, ['general'])
        self.org.business_types.append('farmacia')

        other = Organization.objects.create(
            name='Otra', rfc='XEXX010101000', razon_social='Otra SA',
            regimen_fiscal='601', codigo_postal='01000',
        )

        self.assertEqual(other.business_types, ['general'])


class CategoryFormTests(TenantTestCase):
    def post(self, **data):
        return self.client.post(reverse('inventory:category_create'), {'name': 'Quesos', **data})

    def test_the_suggested_unit_is_saved(self):
        self.assertEqual(self.post(default_unit='kg').status_code, 302)
        self.assertEqual(Category.objects.get(organization=self.org).default_unit, 'kg')

    def test_the_suggested_unit_is_optional(self):
        self.assertEqual(self.post().status_code, 302)
        self.assertEqual(Category.objects.get(organization=self.org).default_unit, '')

    def test_an_unknown_unit_is_rejected(self):
        response = self.post(default_unit='xx')

        self.assertEqual(response.status_code, 200)
        self.assertIn('default_unit', response.context['form'].errors)
        self.assertFalse(Category.objects.filter(organization=self.org).exists())

    def test_the_form_offers_the_unit_field(self):
        html = self.client.get(reverse('inventory:category_create')).content.decode()

        self.assertIn('name="default_unit"', html)
        self.assertIn('Sin sugerencia', html)
