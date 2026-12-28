from datetime import datetime, timezone
from decimal import Decimal
from unittest import mock
from xml.etree import ElementTree

from django.urls import reverse

from apps.inventory.models import Product, ProductPresentation
from apps.sales.models import Sale, SaleItem
from apps.users.testing import TenantTestCase

from . import cfdi
from .models import Invoice, InvoiceItem

D = Decimal
NS = {'cfdi': 'http://www.sat.gob.mx/cfd/4'}


class InvoiceTests(TenantTestCase):
    def invoice_for(self, **product_fields):
        product = Product.objects.create(
            organization=self.org, name='Otro', price=D('100'), **product_fields,
        )
        return cfdi.create_invoice_from_sale(self.paid_sale(product), self.customer, self.org)

    def make_product(self, name='Granel', price='100', **fields):
        return Product.objects.create(
            organization=self.org, name=name, price=D(price), **fields,
        )

    def make_sale(self, *lines, **sale_fields):
        sale = Sale.objects.create(
            organization=self.org, branch=self.branch, created_by=self.admin, **sale_fields,
        )
        for line in lines:
            line.setdefault('unit_price', line['product'].price)
            line.setdefault('tax_rate', D('16'))
            SaleItem.objects.create(organization=self.org, sale=sale, **line)
        sale.calculate_total()
        sale.refresh_from_db()
        return sale

    def invoice_of(self, sale):
        invoice = cfdi.create_invoice_from_sale(sale, self.customer, self.org)
        invoice.refresh_from_db()
        return invoice

    def assert_matches(self, invoice, sale):
        self.assertEqual(invoice.total, sale.total)
        self.assertEqual(invoice.tax, sale.tax)
        self.assertEqual(invoice.balance, sale.total)

    def xml_of(self, invoice):
        return ElementTree.fromstring(cfdi.generate_cfdi_xml(invoice, self.org).encode())

    def assert_xml_adds_up(self, invoice):
        root = self.xml_of(invoice)
        concepts = root.findall('cfdi:Conceptos/cfdi:Concepto', NS)
        transfers = root.findall('cfdi:Impuestos/cfdi:Traslados/cfdi:Traslado', NS)
        amounts = [D(c.get('Importe')) for c in concepts]
        discounts = [D(c.get('Descuento', '0')) for c in concepts]
        for concept, amount, discount in zip(concepts, amounts, discounts):
            product = D(concept.get('Cantidad')) * D(concept.get('ValorUnitario'))
            self.assertEqual(product.quantize(D('0.01')), amount)
            self.assertLessEqual(discount, amount)
        self.assertEqual(D(root.get('SubTotal')), sum(amounts))
        self.assertEqual(D(root.get('Descuento', '0')), sum(discounts) + invoice.discount)
        self.assertEqual(
            sum(D(t.get('Base')) for t in transfers),
            sum(a - d for c, a, d in zip(concepts, amounts, discounts)
                if c.get('ObjetoImp') == '02'),
        )
        tax = sum((D(t.get('Importe')) for t in transfers), D('0'))
        self.assertEqual(tax, invoice.tax)
        self.assertEqual(
            D(root.get('Total')),
            D(root.get('SubTotal')) - D(root.get('Descuento', '0')) + tax,
        )
        self.assertEqual(D(root.get('Total')), invoice.total)
        return root

    def test_invoice_matches_sale_to_the_cent(self):
        bulk = self.make_product('Clavo', '180', base_unit='kg')
        other = self.make_product('Tornillo', '10.05', base_unit='kg')
        sale = self.make_sale(
            {'product': bulk, 'quantity': D('0.139'), 'requested_amount': D('25')},
            {'product': other, 'quantity': D('0.5')},
        )
        invoice = self.invoice_of(sale)
        self.assertEqual(sale.total, D('30.03'))
        self.assert_matches(invoice, sale)
        self.assertEqual(invoice.subtotal, sale.subtotal)
        self.assert_xml_adds_up(invoice)

    def test_invoice_with_discount_and_shipping(self):
        sale = self.make_sale(
            {'product': self.product, 'quantity': D('2')},
            shipping_cost=D('50'), discount=D('10'),
        )
        invoice = self.invoice_of(sale)
        self.assertEqual(sale.total, D('240.00'))
        self.assert_matches(invoice, sale)
        self.assertEqual(invoice.discount, D('10.00'))
        shipping = invoice.items.get(description='Envío')
        self.assertEqual(
            (shipping.quantity, shipping.subtotal, shipping.tax_rate, shipping.tax_amount),
            (D('1'), D('50'), D('0'), D('0')),
        )
        root = self.assert_xml_adds_up(invoice)
        self.assertEqual(root.get('Descuento'), '10.00')

    def test_coupon_and_loyalty_discounts_are_sale_level(self):
        sale = self.make_sale(
            {'product': self.product, 'quantity': D('1')},
            discount=D('1'), coupon_discount=D('2.50'), loyalty_discount=D('3'),
        )
        invoice = self.invoice_of(sale)
        self.assertEqual(invoice.discount, D('6.50'))
        self.assert_matches(invoice, sale)
        self.assert_xml_adds_up(invoice)

    def test_line_discount_is_reported_without_tax(self):
        sale = self.make_sale(
            {'product': self.product, 'quantity': D('3'), 'discount_amount': D('17')},
        )
        invoice = self.invoice_of(sale)
        item = invoice.items.get()
        # 300 con IVA = 258.62 sin IVA; 283 con IVA = 243.97.
        self.assertEqual(
            (item.subtotal, item.discount, item.unit_price),
            (D('243.97'), D('14.65'), D('86.206667')),
        )
        self.assert_matches(invoice, sale)
        root = self.assert_xml_adds_up(invoice)
        concept = root.find('cfdi:Conceptos/cfdi:Concepto', NS)
        self.assertEqual((concept.get('Importe'), concept.get('Descuento')), ('258.62', '14.65'))
        self.assertEqual(root.get('Descuento'), '14.65')

    def test_sale_mixing_legacy_and_tax_included_lines(self):
        sale = self.make_sale(
            {'product': self.product, 'quantity': D('3'), 'discount_amount': D('10'),
             'price_includes_tax': False},
            {'product': self.product, 'quantity': D('1'), 'discount_amount': D('5')},
            {'product': self.make_product('Libro'), 'quantity': D('1'), 'tax_rate': D('8')},
            shipping_cost=D('35.50'), coupon_discount=D('20'),
        )
        invoice = self.invoice_of(sale)
        legacy = invoice.items.order_by('pk').first()
        self.assertEqual(
            (legacy.subtotal, legacy.tax_amount, legacy.discount, legacy.unit_price),
            (D('290.00'), D('46.40'), D('10.00'), D('100')),
        )
        self.assert_matches(invoice, sale)
        self.assert_xml_adds_up(invoice)

    def test_xml_precision(self):
        bulk = self.make_product('Clavo', '180', base_unit='kg')
        sale = self.make_sale(
            {'product': bulk, 'quantity': D('0.139'), 'requested_amount': D('25')},
        )
        invoice = self.invoice_of(sale)
        xml = cfdi.generate_cfdi_xml(invoice, self.org)
        self.assertIn('Cantidad="0.139"', xml)
        self.assertIn('ValorUnitario="155.035971"', xml)
        self.assertIn('ClaveUnidad="KGM"', xml)
        self.assertNotIn('Descuento=', xml)
        self.assertEqual(invoice.items.get().unit_label, 'kg')

    def test_presentation_unit_keys(self):
        names = ['Caja con 12', 'CAJA', 'Bulto', 'Cajetilla']
        sale = self.make_sale(*[
            {'product': self.product, 'quantity': D('1'), 'unit_factor': D('12'),
             'presentation': ProductPresentation.objects.create(
                 organization=self.org, product=self.product, name=name, factor=D('12'),
             )}
            for name in names
        ])
        items = self.invoice_of(sale).items.order_by('pk')
        self.assertEqual(
            [(i.unit_label, i.clave_unidad) for i in items],
            list(zip(names, ['XBX', 'XBX', 'H87', 'H87'])),
        )

    def test_unit_key_comes_from_the_unit_sold(self):
        product = self.make_product('Cable', base_unit='m')
        sale = self.make_sale({'product': product, 'quantity': D('2')})
        product.base_unit = 'rollo'
        product.save()
        self.assertEqual(self.invoice_of(sale).items.get().clave_unidad, 'MTR')

    def test_zero_quantity_line_is_not_invoiced(self):
        sale = self.make_sale(
            {'product': self.product, 'quantity': D('1')},
            {'product': self.product, 'quantity': D('0')},
        )
        invoice = self.invoice_of(sale)
        self.assertEqual(invoice.items.count(), 1)
        self.assert_matches(invoice, sale)

    def test_exempt_product_is_not_taxed(self):
        invoice = self.invoice_for(is_taxable=False)
        self.assertEqual((invoice.tax, invoice.total), (D('0'), D('100')))
        self.assertNotIn('Traslado ', cfdi.generate_cfdi_xml(invoice, self.org))

    def test_product_rate_is_respected_in_xml(self):
        invoice = self.invoice_for(tax_rate=D('8'))
        self.assertEqual(
            (invoice.subtotal, invoice.tax, invoice.total),
            (D('92.59'), D('7.41'), D('100.00')),
        )
        self.assertIn('TasaOCuota="0.080000"', cfdi.generate_cfdi_xml(invoice, self.org))

    def test_item_with_default_tax_rate_saves(self):
        invoice = self.invoice_for()
        item = InvoiceItem.objects.create(
            organization=self.org, invoice=invoice, description='x', unit_price=D('10'),
        )
        self.assertEqual(item.tax_amount, D('1.6'))

    def test_manual_item_amounts_round_half_up(self):
        invoice = self.invoice_for()
        item = InvoiceItem.objects.create(
            organization=self.org, invoice=invoice, description='x',
            quantity=D('0.5'), unit_price=D('10.05'), tax_rate=D('10'),
        )
        self.assertEqual((item.subtotal, item.tax_amount), (D('5.03'), D('0.50')))

    def test_fixed_amounts_are_not_recalculated(self):
        invoice = self.invoice_for()
        item = invoice.items.get()
        item.save()
        item.refresh_from_db()
        self.assertEqual((item.subtotal, item.tax_amount), (D('86.21'), D('13.79')))

    def test_detail_shows_sale_discount(self):
        sale = self.make_sale(
            {'product': self.product, 'quantity': D('1')}, discount=D('7.25'),
        )
        invoice = self.invoice_of(sale)
        response = self.client.get(reverse('finance:invoice_detail', args=[invoice.pk]))
        self.assertContains(response, 'Descuento')

    # Una factura falla completa o no existe: sin factura a medias y sin folio gastado

    def fail_after_the_items(self):
        # El error llega cuando la factura y sus conceptos ya están escritos.
        return mock.patch.object(Invoice, 'calculate_totals', side_effect=RuntimeError('falla'))

    def test_failed_invoice_leaves_nothing_and_does_not_use_up_the_folio(self):
        sale = self.paid_sale()
        with self.fail_after_the_items():
            with self.assertRaises(RuntimeError):
                cfdi.create_invoice_from_sale(sale, self.customer, self.org)
        self.assertFalse(Invoice.objects.exists())
        self.assertFalse(InvoiceItem.objects.exists())
        invoice = cfdi.create_invoice_from_sale(sale, self.customer, self.org)
        self.assertEqual(invoice.folio, 1)
        self.assertEqual(invoice.items.count(), 1)

    def test_failed_invoice_from_the_view_leaves_nothing(self):
        sale = self.paid_sale()
        self.client.raise_request_exception = False
        with self.fail_after_the_items():
            response = self.client.post(
                reverse('finance:invoice_from_sale', args=[sale.pk]),
                {'customer': self.customer.pk},
            )
        self.assertEqual(response.status_code, 500)
        self.assertFalse(Invoice.objects.exists())
        self.assertFalse(InvoiceItem.objects.exists())
        response = self.client.post(
            reverse('finance:invoice_from_sale', args=[sale.pk]), {'customer': self.customer.pk},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Invoice.objects.get().folio, 1)


class InvoiceOnceTests(TenantTestCase):
    def test_a_second_request_for_the_same_sale_returns_the_same_invoice(self):
        sale = Sale.objects.create(organization=self.org, branch=self.branch, status='paid', total=D('116'))
        first = cfdi.create_invoice_from_sale(sale, self.customer, self.org)
        again = cfdi.create_invoice_from_sale(sale, self.customer, self.org)
        self.assertEqual(first.pk, again.pk)
        self.assertEqual(Invoice.objects.count(), 1)

    def test_the_date_is_the_local_one_not_utc(self):
        # 2026-03-02 03:00 UTC todavía es 1 de marzo en México.
        sale = Sale.objects.create(organization=self.org, branch=self.branch, status='paid', total=D('116'))
        with mock.patch('django.utils.timezone.now', return_value=datetime(2026, 3, 2, 3, tzinfo=timezone.utc)):
            invoice = cfdi.create_invoice_from_sale(sale, self.customer, self.org)
        self.assertEqual(str(invoice.date), '2026-03-01')
