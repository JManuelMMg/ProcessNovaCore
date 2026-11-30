from decimal import Decimal

from django.urls import reverse

from apps.inventory.models import Product
from apps.users.testing import TenantTestCase

from . import cfdi
from .models import InvoiceItem


class InvoiceTests(TenantTestCase):
    def invoice_for(self, **product_fields):
        product = Product.objects.create(
            organization=self.org, name='Otro', price=Decimal('100'), **product_fields,
        )
        return cfdi.create_invoice_from_sale(self.paid_sale(product), self.customer, self.org)

    def test_exempt_product_is_not_taxed(self):
        invoice = self.invoice_for(is_taxable=False)
        self.assertEqual((invoice.tax, invoice.total), (Decimal('0'), Decimal('100')))
        self.assertNotIn('Traslado ', cfdi.generate_cfdi_xml(invoice, self.org))

    def test_product_rate_is_respected_in_xml(self):
        invoice = self.invoice_for(tax_rate=Decimal('8'))
        self.assertEqual(invoice.total, Decimal('108'))
        self.assertIn('TasaOCuota="0.080000"', cfdi.generate_cfdi_xml(invoice, self.org))

    def test_item_with_default_tax_rate_saves(self):
        invoice = self.invoice_for()
        item = InvoiceItem.objects.create(
            organization=self.org, invoice=invoice, description='x', unit_price=Decimal('10'),
        )
        self.assertEqual(item.tax_amount, Decimal('1.6'))

    def test_stamp_requires_post(self):
        invoice = self.invoice_for()
        response = self.client.get(reverse('finance:invoice_stamp', args=[invoice.pk]))
        self.assertEqual(response.status_code, 405)
        invoice.refresh_from_db()
        self.assertEqual(invoice.cfdi_status, 'pending')
