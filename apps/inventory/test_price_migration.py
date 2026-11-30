from decimal import Decimal
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.db.models.query import QuerySet

from apps.sales.test_migrations import MigrationTestCase
from apps.users.testing import TenantTestCase

from .models import PriceChange, Product

D = Decimal
# Estado anterior a esta etapa de precios.
BEFORE = [
    ('inventory', '0009_units_presentations'),
    ('sales', '0009_copy_base_quantity'),
    ('logistics', '0007_decimal_items'),
]
# Todo lo previo a la conversión de precios.
BEFORE_CONVERSION = [
    ('sales', '0011_delete_draft_sales'),
    ('logistics', '0008_price_includes_tax'),
]


class PriceMigrationTests(MigrationTestCase):
    def create_data(self):
        old = self.rewind(BEFORE).get_model
        org = old('users', 'Organization').objects.create(name='Org', rfc='XAXX010101000')
        branch = old('users', 'Branch').objects.create(organization=org, name='Matriz')
        products = old('inventory', 'Product').objects
        self.taxed = products.create(organization=org, name='Gravado', sku='G', price=D('100')).pk
        self.exempt = products.create(
            organization=org, name='Exento', sku='E', price=D('50'), is_taxable=False,
        ).pk
        self.zero_rate = products.create(
            organization=org, name='Tasa cero', sku='Z', price=D('30'), tax_rate=D('0'),
        ).pk
        # Con centavos: 10.30 x 1.16 = 11.948 -> 11.95.
        self.rounded = products.create(
            organization=org, name='Redondeo', sku='R', price=D('10.30'),
        ).pk
        old('inventory', 'Stock').objects.create(
            organization=org, product_id=self.taxed, branch=branch, quantity=7,
        )
        presentation = old('inventory', 'ProductPresentation').objects.create(
            organization=org, product_id=self.taxed, name='Caja', factor=D('12'),
        )
        sales = old('sales', 'Sale').objects
        lines = old('sales', 'SaleItem').objects
        customer = old('crm', 'Customer').objects.create(organization=org, name='Cliente')
        self.sales = {}
        for key, status in (
            ('paid', 'paid'), ('draft', 'draft'), ('pending', 'pending'),
            ('draft_paid', 'draft'), ('draft_refund', 'draft'),
            ('draft_income', 'draft'), ('draft_invoice', 'draft'),
        ):
            sale = sales.create(
                organization=org, number=key, status=status,
                subtotal=D('100'), tax=D('16'), total=D('116'),
            )
            lines.create(
                organization=org, sale=sale, product_id=self.taxed, quantity=1,
                presentation=presentation if key == 'draft' else None,
                unit_price=D('100'), subtotal=D('100'), tax_amount=D('16'), total=D('116'),
            )
            self.sales[key] = sale.pk
        old('sales', 'SalesPayment').objects.create(
            organization=org, sale_id=self.sales['draft_paid'], amount=D('50'),
        )
        old('sales', 'Refund').objects.create(
            organization=org, sale_id=self.sales['draft_refund'], amount=D('5'), reason='x',
        )
        old('finance', 'Income').objects.create(
            organization=org, sale_id=self.sales['draft_income'], amount=D('5'), date='2026-01-01',
        )
        old('finance', 'Invoice').objects.create(
            organization=org, sale_id=self.sales['draft_invoice'], customer=customer,
            number='F1', date='2026-01-01',
        )
        order = old('logistics', 'Order').objects.create(
            organization=org, customer=customer, number='O1', total=D('116'),
        )
        old('logistics', 'OrderItem').objects.create(
            organization=org, order=order, product_id=self.taxed, quantity=1,
            price=D('100'), subtotal=D('100'), tax_amount=D('16'), total=D('116'),
        )

    def assertPrices(self, apps, **expected):
        prices = dict(apps.get_model('inventory', 'Product').objects.values_list('pk', 'price'))
        for name, price in expected.items():
            self.assertEqual(prices[getattr(self, name)], D(price), name)

    def assertConverted(self, apps):
        self.assertPrices(apps, taxed='116.00', exempt='50.00', zero_rate='30.00', rounded='11.95')
        changes = apps.get_model('inventory', 'PriceChange').objects.order_by('product_id')
        self.assertEqual(
            list(changes.values_list('product_id', 'old_price', 'new_price', 'tax_rate')),
            [
                (self.taxed, D('100'), D('116'), D('16')),
                (self.rounded, D('10.30'), D('11.95'), D('16')),
            ],
        )

    def test_migration(self):
        self.create_data()
        apps = self.migrate()
        get = apps.get_model

        self.assertConverted(apps)
        self.assertEqual(str(get('inventory', 'Stock').objects.get().quantity), '7.000')
        # Solo se borra el borrador que no tiene dinero ni documentos ligados.
        self.assertEqual(
            set(get('sales', 'Sale').objects.values_list('pk', flat=True)),
            {pk for key, pk in self.sales.items() if key != 'draft'},
        )
        lines = get('sales', 'SaleItem').objects
        self.assertEqual(lines.count(), len(self.sales) - 1)
        for line in lines.all():
            self.assertFalse(line.price_includes_tax)
            self.assertEqual((line.unit_price, line.total), (D('100'), D('116')))
        self.assertEqual(get('sales', 'Sale').objects.get(pk=self.sales['paid']).total, D('116'))
        self.assertEqual(get('sales', 'SalesPayment').objects.count(), 1)
        self.assertEqual(get('sales', 'Refund').objects.count(), 1)
        self.assertEqual(get('finance', 'Income').objects.get().sale_id, self.sales['draft_income'])
        self.assertEqual(get('finance', 'Invoice').objects.get().sale_id, self.sales['draft_invoice'])
        self.assertEqual(get('inventory', 'ProductPresentation').objects.count(), 1)
        order_line = get('logistics', 'OrderItem').objects.get()
        self.assertFalse(order_line.price_includes_tax)
        self.assertEqual((order_line.price, order_line.total), (D('100'), D('116')))

        # Las filas nuevas ya nacen con el impuesto incluido.
        for app, model in (('sales', 'SaleItem'), ('logistics', 'OrderItem')):
            self.assertTrue(get(app, model)._meta.get_field('price_includes_tax').default)

    def test_stopping_halfway_does_not_convert_twice(self):
        self.create_data()
        apps = self.migrate(BEFORE_CONVERSION)
        self.assertPrices(apps, taxed='100', rounded='10.30')
        self.assertFalse(apps.get_model('sales', 'SaleItem').objects.filter(price_includes_tax=True))

        # La conversión falla a la mitad: se revierte completa.
        with mock.patch.object(QuerySet, 'bulk_update', side_effect=RuntimeError('corte')):
            with self.assertRaises(RuntimeError):
                self.migrate()
        apps = self.migrate(BEFORE_CONVERSION)
        self.assertPrices(apps, taxed='100', rounded='10.30')
        self.assertEqual(apps.get_model('inventory', 'PriceChange').objects.count(), 0)

        self.assertConverted(self.migrate())
        # Aunque se vuelva a ejecutar, los productos con PriceChange se omiten.
        self.assertConverted(self.rewind(BEFORE_CONVERSION))
        self.assertConverted(self.migrate())


class ExportPriceChangesTests(TenantTestCase):
    def export(self):
        out = StringIO()
        call_command('export_price_changes', stdout=out)
        return out.getvalue().splitlines()

    def test_header_without_changes(self):
        self.assertEqual(
            self.export(), ['organizacion,sku,producto,precio_anterior,precio_nuevo,tasa'],
        )

    def test_rows(self):
        product = Product.objects.create(
            organization=self.org, name='=Tubo, 1/2"', sku='T1', price=D('116'),
        )
        PriceChange.objects.create(
            organization=self.org, product=product,
            old_price=D('100'), new_price=D('116'), tax_rate=D('16'),
        )
        # Un nombre que parece fórmula no debe ejecutarse al abrirlo en una hoja de cálculo.
        self.assertEqual(self.export()[1:], ['Org,T1,"\'=Tubo, 1/2""",100.00,116.00,16.00'])
