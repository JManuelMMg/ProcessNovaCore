import re
from decimal import Decimal
from unittest import mock

from django.db import IntegrityError
from django.urls import reverse

from apps.inventory.models import Product, ProductPresentation, Stock, StockMovement
from apps.inventory.services import barcode_in_use
from apps.users.models import Organization
from apps.users.testing import TenantTestCase


class CategoryRedirectTests(TenantTestCase):
    def create(self, name, next_url):
        url = reverse('inventory:category_create')
        return self.client.post(f'{url}?next={next_url}', {'name': name})

    def test_external_next_is_ignored(self):
        response = self.create('A', 'https://example.org/x')
        self.assertEqual(response['Location'], reverse('inventory:category_list'))

    def test_local_next_is_followed(self):
        response = self.create('B', '/inventory/stocks/')
        self.assertEqual(response['Location'], '/inventory/stocks/')


class ProductPostMixin:
    """Arma el POST del formulario de producto con su formset de presentaciones."""

    def payload(self, rows=(), initial=0, **fields):
        data = {
            'name': 'Cemento', 'sku': '', 'barcode': '', 'description': '',
            'base_unit': 'pza', 'price': '10.00', 'cost': '', 'is_taxable': 'on',
            'tax_rate': '16', 'category': '', 'new_category_name': '', 'initial_stock': '0',
            'presentations-TOTAL_FORMS': str(len(rows)),
            'presentations-INITIAL_FORMS': str(initial),
            'presentations-MIN_NUM_FORMS': '0',
            'presentations-MAX_NUM_FORMS': '1000',
            **fields,
        }
        for index, row in enumerate(rows):
            row = {'name': '', 'factor': '', 'barcode': '', 'price': '', 'is_active': 'on', **row}
            for key, value in row.items():
                if value is not None:  # None: casilla sin marcar.
                    data[f'presentations-{index}-{key}'] = str(value)
        return data

    def create(self, rows=(), **fields):
        return self.client.post(reverse('inventory:product_create'), self.payload(rows, **fields))

    def edit(self, product, rows=(), initial=0, **fields):
        fields = {
            'name': product.name, 'sku': product.sku, 'barcode': product.barcode or '',
            'base_unit': product.base_unit, 'price': str(product.price), **fields,
        }
        return self.client.post(
            reverse('inventory:product_edit', args=[product.pk]),
            self.payload(rows, initial, **fields),
        )

    def row(self, presentation, **fields):
        return {
            'id': presentation.id, 'product': presentation.product_id,
            'name': presentation.name, 'factor': presentation.factor,
            'barcode': presentation.barcode,
            'price': '' if presentation.price is None else presentation.price,
            'is_active': 'on' if presentation.is_active else None,
            **fields,
        }

    def make_presentation(self, product, **fields):
        fields = {'name': 'Caja', 'factor': Decimal('12'), **fields}
        return ProductPresentation.objects.create(
            organization=product.organization, product=product, **fields,
        )

    def other_org_product(self, **fields):
        org = Organization.objects.create(
            name='Otra', rfc='XEXX010101000', razon_social='Otra SA',
            regimen_fiscal='601', codigo_postal='01000',
        )
        return Product.objects.create(organization=org, name='Ajeno', price=Decimal('5'), **fields)


class ProductCreateTests(ProductPostMixin, TenantTestCase):
    def assertNothingCreated(self, response):
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Product.objects.filter(name='Cemento').exists())
        self.assertFalse(ProductPresentation.objects.exists())

    def test_create_kg_product_with_presentation(self):
        response = self.create(
            [{'name': 'Bulto 50 kg', 'factor': '50', 'barcode': 'BULTO-50', 'price': '480'}],
            base_unit='kg', initial_stock='12,5', barcode='CEM-1',
        )
        product = Product.objects.get(name='Cemento')
        self.assertRedirects(response, reverse('inventory:product_detail', args=[product.pk]))
        self.assertEqual((product.base_unit, product.organization), ('kg', self.org))
        presentation = product.presentations.get()
        self.assertEqual(presentation.organization, self.org)
        self.assertEqual(
            (presentation.name, presentation.factor, presentation.barcode,
             presentation.price, presentation.is_active),
            ('Bulto 50 kg', Decimal('50'), 'BULTO-50', Decimal('480'), True),
        )
        self.assertEqual(Stock.objects.get(product=product).quantity, Decimal('12.500'))
        movement = StockMovement.objects.get(product=product)
        self.assertEqual(
            (movement.type, movement.quantity, movement.quantity_before,
             movement.quantity_after, movement.created_by),
            ('in', Decimal('12.500'), Decimal('0'), Decimal('12.500'), self.admin),
        )

    def test_tax_fields_are_saved(self):
        self.create(is_taxable='', tax_rate='8')
        product = Product.objects.get(name='Cemento')
        self.assertFalse(product.is_taxable)
        self.assertEqual(product.tax_rate, Decimal('8'))

    def test_empty_barcodes_do_not_collide(self):
        self.create()
        response = self.create(
            [{'name': 'Caja', 'factor': '12'}, {'name': 'Reja', 'factor': '24'}], name='Dos',
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Product.objects.filter(barcode__isnull=True).count(), 3)

    def test_untouched_extra_row_is_ignored(self):
        self.assertEqual(self.create([{}]).status_code, 302)
        self.assertFalse(ProductPresentation.objects.exists())

    def test_fraction_rejected_for_whole_unit_stock(self):
        response = self.create(initial_stock='0.5')
        self.assertContains(response, 'solo admite cantidades enteras')
        self.assertNothingCreated(response)

    def test_invalid_initial_stock(self):
        for raw in ('-1', 'abc', 'NaN', 'sNaN', 'Infinity', '1e20'):
            with self.subTest(raw=raw):
                response = self.create(initial_stock=raw, base_unit='kg')
                self.assertNothingCreated(response)
                self.assertIn('initial_stock', response.context['form'].errors)

    def test_blank_initial_stock_is_zero(self):
        self.assertEqual(self.create(initial_stock='').status_code, 302)
        self.assertFalse(Stock.objects.filter(product__name='Cemento').exists())

    def test_fraction_rejected_for_whole_unit_factor(self):
        response = self.create([{'name': 'Media', 'factor': '0.5'}])
        self.assertContains(response, 'solo admite cantidades enteras')
        self.assertNothingCreated(response)

    def test_invalid_presentation_saves_nothing(self):
        for factor in ('0', '-1', '0.0001', ''):
            with self.subTest(factor=factor):
                self.assertNothingCreated(self.create(
                    [{'name': 'Caja', 'factor': factor}], base_unit='kg', initial_stock='1',
                ))

    def test_negative_money_and_tax_rejected(self):
        for fields in ({'price': '-1'}, {'cost': '-1'}, {'tax_rate': '-1'}, {'tax_rate': '101'}):
            with self.subTest(fields=fields):
                self.assertNothingCreated(self.create(**fields))
        self.assertNothingCreated(self.create([{'name': 'Caja', 'factor': '2', 'price': '-1'}]))

    def test_duplicate_sku_is_a_form_error(self):
        response = self.create(sku=self.product.sku)
        self.assertContains(response, 'Ya existe un producto con este SKU')
        self.assertNothingCreated(response)

    def test_form_page(self):
        response = self.client.get(reverse('inventory:product_create'))
        self.assertContains(response, 'Precio de venta (con IVA)')
        self.assertContains(response, 'name="base_unit"')
        self.assertContains(response, 'presentations-TOTAL_FORMS')
        self.assertContains(response, 'presentations-__prefix__-factor')


class BarcodeUniquenessTests(ProductPostMixin, TenantTestCase):
    def setUp(self):
        super().setUp()
        self.product.barcode = 'ABC-1'
        self.product.save()
        self.box = self.make_presentation(self.product, barcode='BOX-1', is_active=False)

    def assertNotCreated(self, response):
        self.assertContains(response, 'ódigo de barras')
        self.assertEqual(Product.objects.count(), 1)
        self.assertEqual(ProductPresentation.objects.count(), 1)

    def test_duplicate_barcode_between_product_and_presentation(self):
        self.assertNotCreated(self.create(barcode='box-1'))
        response = self.create([{'name': 'C', 'factor': '2', 'barcode': 'abc-1'}])
        self.assertTrue(response.context['presentations'].forms[0].errors['barcode'])
        self.assertNotCreated(response)

    def test_duplicate_between_products_and_between_presentations(self):
        response = self.create(barcode=' abc-1 ')
        self.assertTrue(response.context['form'].errors['barcode'])
        self.assertNotCreated(response)
        response = self.create([{'name': 'C', 'factor': '2', 'barcode': 'Box-1'}])
        self.assertTrue(response.context['presentations'].forms[0].errors['barcode'])
        self.assertNotCreated(response)

    def test_duplicate_inside_same_formset(self):
        response = self.create([
            {'name': 'A', 'factor': '2', 'barcode': 'X-1'},
            {'name': 'B', 'factor': '3', 'barcode': 'x-1'},
        ])
        self.assertTrue(response.context['presentations'].forms[1].errors['barcode'])
        self.assertNotCreated(response)

    def test_own_barcode_equal_to_own_presentation(self):
        response = self.create([{'name': 'A', 'factor': '2', 'barcode': 'n-1'}], barcode='N-1')
        self.assertTrue(response.context['presentations'].forms[0].errors['barcode'])
        self.assertNotCreated(response)

    def test_edit_to_barcode_of_unsubmitted_own_presentation(self):
        response = self.edit(self.product, barcode='box-1')
        self.assertContains(response, 'ya lo usa una presentación')
        self.product.refresh_from_db()
        self.assertEqual(self.product.barcode, 'ABC-1')

    def test_unchanged_codes_can_be_saved_again(self):
        response = self.edit(self.product, [self.row(self.box)], initial=1)
        self.assertEqual(response.status_code, 302)

    def test_barcode_can_move_from_product_to_presentation(self):
        response = self.edit(
            self.product, [self.row(self.box, barcode='ABC-1')], initial=1, barcode='BOX-1',
        )
        self.assertEqual(response.status_code, 302)
        self.product.refresh_from_db()
        self.box.refresh_from_db()
        self.assertEqual((self.product.barcode, self.box.barcode), ('BOX-1', 'ABC-1'))

    def test_other_organization_codes_are_free(self):
        self.other_org_product(barcode='SHARED')
        self.assertEqual(self.create(barcode='SHARED').status_code, 302)

    def test_unprintable_barcode_rejected(self):
        self.assertNotCreated(self.create(barcode='a\tb'))
        self.assertNotCreated(self.create([{'name': 'C', 'factor': '2', 'barcode': 'a\tb'}]))

    def test_barcode_in_use(self):
        self.assertTrue(barcode_in_use(self.org, ' abc-1 '))
        self.assertTrue(barcode_in_use(self.org, 'box-1'))
        for code in ('', '   ', None, 'otro'):
            self.assertFalse(barcode_in_use(self.org, code))
        self.assertFalse(barcode_in_use(self.org, 'abc-1', exclude_product=self.product))
        self.assertFalse(barcode_in_use(self.org, 'box-1', exclude_product=self.product))
        self.assertFalse(barcode_in_use(self.org, 'box-1', exclude_presentation=self.box))
        self.assertTrue(barcode_in_use(self.org, 'abc-1', exclude_presentation=self.box))
        self.assertTrue(barcode_in_use(self.org, 'abc-1', exclude_product=Product()))
        self.assertFalse(barcode_in_use(self.other_org_product().organization, 'abc-1'))


class ProductEditTests(ProductPostMixin, TenantTestCase):
    def assertUnitLocked(self, response):
        self.assertContains(response, 'No se puede cambiar la unidad base')
        self.product.refresh_from_db()
        self.assertEqual(self.product.base_unit, 'pza')

    def test_base_unit_locked_with_stock(self):
        self.assertUnitLocked(self.edit(self.product, base_unit='kg'))

    def test_base_unit_locked_with_movements_and_no_stock(self):
        StockMovement.objects.create(
            organization=self.org, product=self.product, stock=self.stock, type='out', quantity=10,
        )
        self.stock.quantity = 0
        self.stock.save()
        self.assertUnitLocked(self.edit(self.product, base_unit='kg'))

    def test_base_unit_free_without_stock_or_movements(self):
        self.stock.quantity = 0
        self.stock.save()
        self.assertEqual(self.edit(self.product, base_unit='kg').status_code, 302)
        self.product.refresh_from_db()
        self.assertEqual(self.product.base_unit, 'kg')

    def test_unit_change_checks_existing_factors(self):
        self.stock.delete()
        self.product.base_unit = 'kg'
        self.product.save()
        half = self.make_presentation(self.product, factor=Decimal('0.5'))
        response = self.edit(self.product, [self.row(half)], initial=1, base_unit='pza')
        self.assertContains(response, 'solo admite cantidades enteras')
        self.product.refresh_from_db()
        self.assertEqual(self.product.base_unit, 'kg')

    def test_locked_product_offers_only_its_unit_and_saves(self):
        response = self.client.get(reverse('inventory:product_edit', args=[self.product.pk]))
        self.assertNotContains(response, '<option value="kg"')
        self.assertEqual(self.edit(self.product, price='20').status_code, 302)

    def test_edit_ignores_initial_stock(self):
        self.assertEqual(self.edit(self.product, initial_stock='5').status_code, 302)
        self.assertEqual(self.stock_quantity(), 10)

    def test_edit_adds_changes_and_deactivates_presentations(self):
        box = self.make_presentation(self.product, price=Decimal('90'))
        response = self.edit(self.product, [
            self.row(box, name='Caja chica', factor='6', price='', is_active=None),
            {'name': 'Reja', 'factor': '24'},
        ], initial=1)
        self.assertEqual(response.status_code, 302)
        box.refresh_from_db()
        self.assertEqual(
            (box.name, box.factor, box.price, box.is_active),
            ('Caja chica', Decimal('6'), None, False),
        )
        self.assertEqual(self.product.presentations.get(name='Reja').organization, self.org)

    def test_delete_flag_does_not_delete(self):
        box = self.make_presentation(self.product)
        self.edit(self.product, [self.row(box, DELETE='on')], initial=1)
        self.assertTrue(ProductPresentation.objects.filter(pk=box.pk).exists())

    def test_presentation_from_other_org_cannot_be_edited(self):
        theirs = self.make_presentation(self.other_org_product(), name='Suya')
        for product_id in (theirs.product_id, self.product.pk):
            with self.subTest(product_id=product_id):
                response = self.edit(
                    self.product,
                    [self.row(theirs, product=product_id, name='Robada')], initial=1,
                )
                self.assertEqual(response.status_code, 200)
        theirs.refresh_from_db()
        self.assertEqual(theirs.name, 'Suya')
        self.assertEqual(ProductPresentation.objects.count(), 1)

    def test_presentation_of_another_product_cannot_be_edited(self):
        other = Product.objects.create(organization=self.org, name='Otro', price=1)
        theirs = self.make_presentation(other, name='Suya')
        response = self.edit(
            self.product, [self.row(theirs, product=self.product.pk, name='Robada')], initial=1,
        )
        self.assertContains(response, 'no pertenece a este producto')
        theirs.refresh_from_db()
        self.assertEqual((theirs.name, theirs.product), ('Suya', other))

    def test_foreign_id_in_new_row_creates_a_new_presentation(self):
        theirs = self.make_presentation(self.other_org_product(), name='Suya')
        self.edit(self.product, [{'id': theirs.id, 'name': 'Mia', 'factor': '2'}])
        theirs.refresh_from_db()
        self.assertEqual(theirs.name, 'Suya')
        self.assertNotEqual(self.product.presentations.get().pk, theirs.pk)

    def test_product_from_other_org_cannot_be_edited(self):
        theirs = self.other_org_product()
        response = self.edit(theirs, name='Robado')
        self.assertEqual(response.status_code, 404)
        theirs.refresh_from_db()
        self.assertEqual(theirs.name, 'Ajeno')

    def test_presentation_error_leaves_product_unchanged(self):
        response = self.edit(self.product, [{'name': 'Caja', 'factor': '0'}], name='Nuevo')
        self.assertEqual(response.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.name, 'Producto')

    def test_integrity_error_rolls_back_and_shows_message(self):
        with mock.patch.object(ProductPresentation, 'save', side_effect=IntegrityError):
            response = self.edit(self.product, [{'name': 'Caja', 'factor': '2'}], name='Nuevo')
        self.assertContains(response, 'No se pudo guardar')
        self.product.refresh_from_db()
        self.assertEqual(self.product.name, 'Producto')

    def test_integrity_error_on_create_shows_message(self):
        with mock.patch.object(ProductPresentation, 'save', side_effect=IntegrityError):
            response = self.create([{'name': 'Caja', 'factor': '2'}])
        self.assertContains(response, 'No se pudo guardar')
        self.assertFalse(Product.objects.filter(name='Cemento').exists())

    def test_names_are_escaped_and_not_in_scripts(self):
        evil = "');alert(1);//</script>"
        self.make_presentation(self.product, name=evil)
        response = self.client.get(reverse('inventory:product_edit', args=[self.product.pk]))
        html = response.content.decode()
        self.assertNotIn(evil, html)
        for script in re.findall(r'<script\b[^>]*>(.*?)</script>', html, re.S):
            self.assertNotIn('alert(1)', script)
