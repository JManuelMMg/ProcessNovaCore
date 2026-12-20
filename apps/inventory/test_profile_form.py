import re

from django.urls import reverse

from apps.inventory.models import Category
from apps.users.testing import TenantTestCase

from .tests import ProductPostMixin
from .units import UNIT_CHOICES, UNITS

ALL_CODES = [code for code, _ in UNIT_CHOICES]
FERRETERIA = ['pza', 'm', 'L', 'kg', 'rollo', 'juego', 'caja']


class ProductFormProfileTests(ProductPostMixin, TenantTestCase):
    def set_types(self, *keys):
        self.org.business_types = list(keys)
        self.org.save()

    def page(self, product=None):
        url = (reverse('inventory:product_edit', args=[product.pk]) if product
               else reverse('inventory:product_create'))
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def units_of(self, html):
        """(grupos, códigos) del selector de unidad base."""
        select = re.search(r'<select[^>]*id="id_base_unit".*?</select>', html, re.S).group(0)
        codes = lambda chunk: re.findall(r'<option value="([^"]+)"', chunk)
        groups = [
            (label, codes(chunk)) for label, chunk
            in re.findall(r'<optgroup label="([^"]+)">(.*?)</optgroup>', select, re.S)
        ]
        return groups, codes(select)

    def test_general_organization_sees_the_units_exactly_as_before(self):
        groups, codes = self.units_of(self.page())

        self.assertEqual(groups, [])
        self.assertEqual(codes, ALL_CODES)

    def test_ferreteria_shows_its_units_first_in_two_groups(self):
        self.set_types('ferreteria')

        groups, codes = self.units_of(self.page())

        self.assertEqual([label for label, _ in groups], ['Para tu negocio', 'Todas'])
        self.assertEqual(groups[0][1], FERRETERIA)
        self.assertEqual(sorted(codes), sorted(UNITS))
        self.assertEqual(len(codes), len(set(codes)))

    def test_a_unit_outside_the_featured_group_is_accepted(self):
        self.set_types('ferreteria')

        response = self.create(base_unit='m3')

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.org.product_set.get(name='Cemento').base_unit, 'm3')

    def test_locked_product_still_offers_only_its_unit(self):
        self.set_types('ferreteria')

        groups, codes = self.units_of(self.page(self.product))

        self.assertEqual(groups, [])
        self.assertEqual(codes, ['pza'])

    def test_unknown_stored_key_does_not_break_the_page(self):
        self.set_types('inventada')

        self.assertEqual(self.units_of(self.page())[1], ALL_CODES)
        self.page(self.product)

    def test_new_product_page_carries_each_category_suggested_unit(self):
        Category.objects.create(organization=self.org, name='Quesos', default_unit='kg')
        Category.objects.create(organization=self.org, name='Sin sugerencia')

        html = self.page()

        self.assertRegex(html, r'<option value="\d+" data-unit="kg">Quesos</option>')
        self.assertRegex(html, r'<option value="\d+">Sin sugerencia</option>')

    def test_only_the_new_product_page_arms_the_suggestion(self):
        self.assertIn('data-suggest-unit', self.page())
        self.assertNotIn('data-suggest-unit', self.page(self.product))
        self.assertIn('js/pn-unit-suggest', self.page())

    def test_a_page_returned_with_errors_keeps_the_chosen_unit(self):
        # La unidad que viene en el envío pudo elegirse a mano: ya no se sugiere encima.
        response = self.create(base_unit='kg', price='')

        self.assertEqual(response.status_code, 200)
        self.assertNotIn('data-suggest-unit', response.content.decode())

    def test_presentation_names_come_from_the_business_types(self):
        def names(html):
            datalist = re.search(r'<datalist id="presentation-names">(.*?)</datalist>', html, re.S)
            return re.findall(r'<option value="([^"]+)"', datalist.group(1))

        self.assertEqual(names(self.page()), ['Caja', 'Paquete'])
        self.set_types('ferreteria')
        html = self.page()
        self.assertIn('Cubeta', names(html))
        self.assertIn('Galón', names(html))
        self.assertIn('list="presentation-names"', html)
