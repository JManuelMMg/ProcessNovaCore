"""Compras: lo que suman al inventario, lo que anotan en Finanzas y cómo se deshacen."""
from decimal import Decimal

from django.utils import timezone

from apps.users.models import Branch, Organization
from apps.users.testing import TenantTestCase

from .models import Product, ProductPresentation, PurchaseOrder, PurchaseOrderItem, Stock, Supplier

D = Decimal


class PurchaseCase(TenantTestCase):
    """Huevo por pieza (caja de 180, hoy cuesta 2.22 y se vende a 3) y queso por kilo."""

    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.egg = Product.objects.create(
            organization=self.org, name='Huevo', price=D('3'), cost=D('2.22'), is_taxable=False)
        self.box = ProductPresentation.objects.create(
            organization=self.org, product=self.egg, name='Caja', factor=D('180'))
        self.cheese = Product.objects.create(
            organization=self.org, name='Queso', price=D('140'), cost=D('102'), base_unit='kg',
            is_taxable=False)
        self.supplier = Supplier.objects.create(organization=self.org, name='Del Valle')

    def stock_of(self, product, branch=None):
        row = Stock.objects.filter(product=product, branch=branch or self.branch).first()
        return row.quantity if row else D('0')

    def foreign_org(self):
        org = Organization.objects.create(
            name='Otra', rfc='XEXX010101000', razon_social='Otra SA',
            regimen_fiscal='601', codigo_postal='01000')
        return org, Branch.objects.create(organization=org, name='Ajena')


class PurchaseDataTests(PurchaseCase):
    def order(self, organization, supplier, number='C-00001'):
        return PurchaseOrder.objects.create(
            organization=organization, supplier=supplier, number=number, date=self.today)

    def test_totals_treat_cost_as_tax_included(self):
        order = self.order(self.org, self.supplier)
        PurchaseOrderItem.objects.create(
            organization=self.org, order=order, product=self.egg,
            quantity=D('2'), unit_price=D('58'), tax_rate=D('16'))
        order.calculate_totals()
        self.assertEqual(
            (order.subtotal, order.tax, order.total), (D('100.00'), D('16.00'), D('116.00')))

    def test_number_can_repeat_across_organizations(self):
        other, _ = self.foreign_org()
        theirs = Supplier.objects.create(organization=other, name='Ajeno')
        self.order(self.org, self.supplier)
        self.order(other, theirs)
        self.assertEqual(PurchaseOrder.objects.filter(number='C-00001').count(), 2)
