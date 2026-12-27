from decimal import Decimal

from django.urls import reverse

from apps.sales.models import Sale
from apps.users.testing import TenantTestCase

from .models import Notification


class SaleNoticeTests(TenantTestCase):
    """El aviso es de una venta cobrada, no de un carrito recién abierto."""

    def notices(self):
        return Notification.objects.filter(type='sale')

    def test_an_open_cart_is_not_announced(self):
        Sale.objects.create(organization=self.org, branch=self.branch, created_by=self.admin, status='draft')
        self.assertEqual(self.notices().count(), 0)

    def test_a_paid_sale_is_announced_once_with_its_total_and_a_working_link(self):
        sale = Sale.objects.create(organization=self.org, branch=self.branch, created_by=self.admin, status='draft')
        sale.total, sale.status = Decimal('196.00'), 'paid'
        sale.save()
        sale.save()
        notice = self.notices().get()
        self.assertIn('$196.00', notice.message)
        self.assertEqual(notice.link, reverse('sales:sale_detail', args=[sale.pk]))
