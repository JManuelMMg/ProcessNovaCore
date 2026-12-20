from unittest import mock

from django.test import SimpleTestCase

from .profiles import BUSINESS_CHOICES, PROFILES, Profile, merge, normalize_name, ordered_unit_choices
from .units import UNIT_CHOICES, UNITS

KEYS = [
    'abarrotes', 'ferreteria', 'cremeria', 'fruteria', 'carniceria', 'papeleria', 'farmacia',
    'materias_primas', 'jarceria', 'refaccionaria', 'materiales', 'general',
]


class ProfileCatalogTests(SimpleTestCase):
    def test_catalog_has_the_twelve_keys_with_general_last(self):
        self.assertEqual([key for key, _ in BUSINESS_CHOICES], KEYS)
        self.assertEqual(BUSINESS_CHOICES[-1], ('general', 'Otro / general'))

    def test_every_suggested_and_featured_unit_exists_in_the_unit_catalog(self):
        for key, profile in PROFILES.items():
            for name, unit in profile.categories:
                with self.subTest(profile=key, category=name):
                    self.assertIn(unit, UNITS)
            for unit in profile.featured_units:
                with self.subTest(profile=key, featured=unit):
                    self.assertIn(unit, UNITS)

    def test_category_names_do_not_repeat_inside_a_profile(self):
        for key, profile in PROFILES.items():
            names = [normalize_name(name) for name, _ in profile.categories]
            with self.subTest(profile=key):
                self.assertEqual(len(names), len(set(names)))

    def test_values_the_spec_pins(self):
        self.assertEqual(
            PROFILES['ferreteria'].featured_units,
            ('pza', 'm', 'L', 'kg', 'rollo', 'juego', 'caja'),
        )
        self.assertIn(('Quesos', 'kg'), PROFILES['cremeria'].categories)
        self.assertIn(('Chiles y hierbas', 'manojo'), PROFILES['fruteria'].categories)
        self.assertIn(('Cemento, cal y yeso', 'saco'), PROFILES['materiales'].categories)
        self.assertIn(('Arena y grava', 'm3'), PROFILES['materiales'].categories)
        self.assertEqual(PROFILES['materiales'].label, 'Materiales de construcción')
        general = PROFILES['general']
        self.assertEqual(general.categories, ())
        self.assertEqual(general.featured_units, ())
        self.assertEqual(general.presentations, ('Caja', 'Paquete'))


class MergeTests(SimpleTestCase):
    def test_union_of_two_profiles_has_no_repeats(self):
        merged = merge(['abarrotes', 'cremeria'])
        names = [name for name, _ in merged.categories]
        self.assertIn('Abarrotes secos', names)
        self.assertIn('Quesos', names)
        self.assertEqual(len(names), len(PROFILES['abarrotes'].categories) + len(PROFILES['cremeria'].categories))
        self.assertIn('Charola', merged.presentations)
        self.assertEqual(len(merged.presentations), len(set(merged.presentations)))
        self.assertEqual(len(merged.featured_units), len(set(merged.featured_units)))
        normalized = [normalize_name(name) for name in names]
        self.assertEqual(len(normalized), len(set(normalized)))

    def test_first_profile_wins_when_a_category_name_repeats(self):
        first = Profile('uno', 'Uno', (('Quesos', 'kg'),), ('kg',), ('Caja',))
        second = Profile('dos', 'Dos', (('quesos ', 'pza'), ('Leche', 'L')), ('pza', 'kg'), ('Caja', 'Bolsa'))
        with mock.patch.dict(PROFILES, {'uno': first, 'dos': second}):
            merged = merge(['uno', 'dos'])
            self.assertEqual(merged.categories, (('Quesos', 'kg'), ('Leche', 'L')))
            self.assertEqual(merged.featured_units, ('kg', 'pza'))
            self.assertEqual(merged.presentations, ('Caja', 'Bolsa'))
            self.assertEqual(merge(['dos', 'uno']).categories[0], ('quesos ', 'pza'))

    def test_unknown_keys_and_empty_list_are_ignored(self):
        self.assertEqual(merge(['inventada', 'ferreteria']), merge(['ferreteria']))
        self.assertEqual(merge([]).categories, ())
        self.assertEqual(merge(['inventada']).keys, ())

    def test_hand_edited_garbage_in_the_stored_list_is_ignored(self):
        self.assertEqual(merge([None, 3, ['x'], {'a': 1}, 'ferreteria']), merge(['ferreteria']))
        for stored in (None, 'ferreteria', 7, {'ferreteria': True}):
            with self.subTest(stored=stored):
                self.assertEqual(merge(stored).keys, ())
                self.assertEqual(ordered_unit_choices(stored), UNIT_CHOICES)

    def test_general_alone_offers_only_caja_and_paquete(self):
        merged = merge(['general'])
        self.assertEqual(merged.presentations, ('Caja', 'Paquete'))
        self.assertEqual(merged.categories, ())
        self.assertEqual(merged.featured_units, ())


class OrderedUnitChoicesTests(SimpleTestCase):
    def test_general_empty_and_unknown_keys_keep_the_current_list(self):
        for keys in (['general'], [], ['inventada']):
            with self.subTest(keys=keys):
                self.assertEqual(ordered_unit_choices(keys), UNIT_CHOICES)

    def test_featured_units_come_first_in_their_own_group(self):
        groups = ordered_unit_choices(['ferreteria'])
        self.assertEqual([label for label, _ in groups], ['Para tu negocio', 'Todas'])
        featured, rest = (codes for _, codes in groups)
        self.assertEqual([code for code, _ in featured], ['pza', 'm', 'L', 'kg', 'rollo', 'juego', 'caja'])
        every = [code for code, _ in featured + rest]
        self.assertEqual(sorted(every), sorted(UNITS))
        self.assertEqual(len(every), len(set(every)))


class NormalizeNameTests(SimpleTestCase):
    def test_spaces_case_and_accents_are_ignored(self):
        self.assertEqual(normalize_name('  Crema   y Mantequilla '), 'crema y mantequilla')
        self.assertEqual(normalize_name('Cremería'), 'cremeria')
