from apps.crm.models import Lead
from apps.inventory.models import Product, Stock
from apps.users.testing import TenantTestCase

from .models import Notification


class NotificationTitleLengthTests(TenantTestCase):
    """Los títulos generados por señales deben caber en Notification.title (max_length)."""

    def setUp(self):
        super().setUp()
        self.title_max = Notification._meta.get_field('title').max_length

    def test_stock_alert_title_fits_title_max_length_with_250_char_product_name(self):
        product = Product.objects.create(
            organization=self.org, name='P' * 250, price=self.product.price,
        )
        Stock.objects.create(
            organization=self.org, product=product, branch=self.branch,
            quantity=0, min_quantity=1,
        )

        notification = Notification.objects.get(type='stock_alert', related_id=Stock.objects.get(product=product).pk)
        self.assertLessEqual(len(notification.title), self.title_max)
        self.assertTrue(notification.title.startswith('Alerta de stock bajo: '))
        self.assertIn('P' * 250, notification.message)

    def test_lead_title_fits_title_max_length_with_255_char_name(self):
        lead = Lead.objects.create(organization=self.org, name='L' * 255)

        notification = Notification.objects.get(type='lead', related_id=lead.pk)
        self.assertLessEqual(len(notification.title), self.title_max)
        self.assertTrue(notification.title.startswith('Nuevo lead: '))
        self.assertIn('L' * 255, notification.message)
