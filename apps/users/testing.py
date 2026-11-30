"""Datos base compartidos por las pruebas."""
from decimal import Decimal

from django.test import TestCase, override_settings

from apps.crm.models import Customer
from apps.inventory.models import Product, Stock
from apps.sales.models import Sale, SaleItem

from .models import Branch, Membership, Organization, User


# Las pruebas no deben depender de haber ejecutado collectstatic.
@override_settings(STORAGES={
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
})
class TenantTestCase(TestCase):
    """Organización con una sucursal, un admin autenticado y un producto con 10 en stock."""

    def setUp(self):
        self.org = Organization.objects.create(
            name='Org', rfc='XAXX010101000', razon_social='Org SA',
            regimen_fiscal='601', codigo_postal='01000',
        )
        self.branch = Branch.objects.create(organization=self.org, name='Matriz', is_main=True)
        self.admin = self.make_user('admin', 'admin_central')
        self.client.force_login(self.admin)
        self.product = Product.objects.create(organization=self.org, name='Producto', price=Decimal('100'))
        self.stock = Stock.objects.create(
            organization=self.org, product=self.product, branch=self.branch,
            quantity=10, min_quantity=1,
        )
        self.customer = Customer.objects.create(organization=self.org, name='Cliente')

    def make_user(self, username, role):
        user = User.objects.create_user(username=username, email=f'{username}@example.test')
        Membership.objects.create(user=user, organization=self.org, role=role, branch=self.branch)
        return user

    def stock_quantity(self):
        self.stock.refresh_from_db()
        return self.stock.quantity

    def paid_sale(self, product=None):
        product = product or self.product
        sale = Sale.objects.create(organization=self.org, branch=self.branch, created_by=self.admin)
        SaleItem.objects.create(
            organization=self.org, sale=sale, product=product, quantity=1,
            unit_price=product.price,
            tax_rate=product.tax_rate if product.is_taxable else Decimal('0'),
        )
        sale.calculate_total()
        sale.status = 'paid'
        sale.save()
        return sale
