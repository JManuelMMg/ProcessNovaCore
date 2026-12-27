from django.urls import reverse

from apps.users.testing import TenantTestCase

from .models import Product


class ProductSearchTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        for name, sku, barcode in (('Queso panela', 'QUE-1', '750111'), ('Refresco', 'REF-9', '750999')):
            Product.objects.create(organization=self.org, name=name, sku=sku, barcode=barcode, price=10)

    def names(self, text):
        response = self.client.get(reverse('inventory:product_list'), {'q': text})
        return [product.name for product in response.context['products']]

    def test_search_by_name_sku_or_barcode(self):
        self.assertEqual(self.names('queso'), ['Queso panela'])
        self.assertEqual(self.names('REF-9'), ['Refresco'])
        self.assertEqual(self.names(' 750111 '), ['Queso panela'])

    def test_no_match_says_so_and_keeps_the_search_box(self):
        html = self.client.get(reverse('inventory:product_list'), {'q': 'zzz'}).content.decode()
        self.assertIn('Ningún producto coincide', html)
        self.assertIn('name="q"', html)
