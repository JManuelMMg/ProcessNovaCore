from django.urls import reverse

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
