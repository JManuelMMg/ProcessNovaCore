"""Compras: lo que suman al inventario, lo que anotan en Finanzas y cómo se deshacen."""
import json
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from apps.finance.models import Expense

from apps.users.models import Branch, Organization
from apps.users.testing import TenantTestCase

from .models import (Product, ProductPresentation, PurchaseOrder, PurchaseOrderItem, Stock,
                     StockMovement, Supplier)
from .purchasing import (Line, PurchaseError, cancel_order, create_order, order_message,
                         pay_purchase, read_lines, register_purchase, reorder_groups,
                         void_purchase, whatsapp_url)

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


class RegisterTests(PurchaseCase):
    def buy(self, *lines, paid=True, date=None, **extra):
        return register_purchase(
            self.org, supplier=self.supplier, branch=self.branch, date=date or self.today,
            lines=list(lines), paid=paid, user=self.admin, **extra)

    def eggs(self, boxes='5', cost='430', **extra):
        return Line(self.egg, self.box, D(boxes), D(cost), **extra)

    def test_purchase_adds_stock_in_presentation_units(self):
        purchase = self.buy(self.eggs(), Line(self.cheese, None, D('4.5'), D('98')))
        self.assertEqual(self.stock_of(self.egg), D('900'))
        self.assertEqual(self.stock_of(self.cheese), D('4.5'))
        self.assertEqual((purchase.number, purchase.status, purchase.total),
                         ('C-00001', 'received', D('2591.00')))
        movement = StockMovement.objects.get(product=self.egg)
        self.assertEqual((movement.type, movement.reference), ('in', 'Compra C-00001'))

    def test_purchase_updates_cost_per_base_unit_and_price_when_given(self):
        self.buy(self.eggs(new_price=D('3.50')), Line(self.cheese, None, D('1'), D('98')))
        self.egg.refresh_from_db()
        self.cheese.refresh_from_db()
        self.assertEqual((self.egg.cost, self.egg.price), (D('2.39'), D('3.50')))
        self.assertEqual((self.cheese.cost, self.cheese.price), (D('98.00'), D('140.00')))

    def test_paid_purchase_records_merchandise_expense_on_purchase_date(self):
        day = self.today - timedelta(days=3)
        purchase = self.buy(self.eggs(), date=day)
        expense = Expense.objects.get()
        self.assertEqual(
            (expense.category, expense.amount, expense.date, expense.branch, expense.supplier),
            ('merchandise', D('2150.00'), day, self.branch, self.supplier))
        self.assertEqual((purchase.paid_on, purchase.expense), (day, expense))

    def test_unpaid_purchase_records_the_expense_the_day_it_is_paid(self):
        purchase = self.buy(self.eggs(), paid=False, date=self.today - timedelta(days=3))
        self.assertFalse(Expense.objects.exists())
        pay_purchase(purchase, user=self.admin, on=self.today)
        self.assertEqual(Expense.objects.get().date, self.today)
        with self.assertRaises(PurchaseError):
            pay_purchase(purchase, user=self.admin, on=self.today)
        self.assertEqual(Expense.objects.count(), 1)

    def test_void_returns_stock_voids_expense_and_restores_cost(self):
        purchase = self.buy(self.eggs())
        void_purchase(purchase, user=self.admin, reason='Capturada dos veces')
        purchase.refresh_from_db()
        self.egg.refresh_from_db()
        self.assertEqual(self.stock_of(self.egg), D('0'))
        self.assertEqual(self.egg.cost, D('2.22'))
        self.assertEqual((purchase.cancel_reason, purchase.cancelled_by),
                         ('Capturada dos veces', self.admin))
        self.assertIsNotNone(Expense.objects.get().cancelled_at)
        with self.assertRaises(PurchaseError):
            void_purchase(purchase, user=self.admin, reason='Otra vez')

    def test_void_keeps_the_cost_of_a_newer_purchase(self):
        first = self.buy(self.eggs())
        self.buy(self.eggs(cost='450'))
        void_purchase(first, user=self.admin, reason='Error')
        self.egg.refresh_from_db()
        self.assertEqual(self.egg.cost, D('2.50'))

    def test_void_is_refused_when_merchandise_is_gone(self):
        purchase = self.buy(self.eggs(), Line(self.cheese, None, D('2'), D('98')))
        Stock.objects.filter(product=self.egg).update(quantity=D('100'))
        with self.assertRaisesMessage(PurchaseError, 'Huevo'):
            void_purchase(purchase, user=self.admin, reason='Error')
        self.assertEqual(self.stock_of(self.cheese), D('2'))
        self.assertIsNone(Expense.objects.get().cancelled_at)

    def test_numbers_are_consecutive_and_one_submission_saves_once(self):
        first = self.buy(self.eggs(), client_key='abc')
        again = self.buy(self.eggs(), client_key='abc')
        second = self.buy(self.eggs())
        self.assertEqual((again.pk, second.number), (first.pk, 'C-00002'))
        self.assertEqual(self.stock_of(self.egg), D('1800'))

    def test_future_date_is_rejected(self):
        with self.assertRaises(PurchaseError):
            self.buy(self.eggs(), date=self.today + timedelta(days=1))


class OrderTests(PurchaseCase):
    def order(self):
        return create_order(
            self.org, supplier=self.supplier, branch=self.branch, user=self.admin,
            lines=[Line(self.egg, self.box, D('5'), D('430'))])

    def test_order_becomes_the_purchase_once(self):
        order = self.order()
        self.assertEqual((order.status, self.stock_of(self.egg)), ('sent', D('0')))
        arrived = dict(supplier=self.supplier, branch=self.branch, date=self.today,
                       paid=False, user=self.admin, order=order,
                       lines=[Line(self.egg, self.box, D('4'), D('430'))])
        purchase = register_purchase(self.org, **arrived)
        self.assertEqual((purchase.pk, purchase.status, self.stock_of(self.egg)),
                         (order.pk, 'received', D('720')))
        with self.assertRaises(PurchaseError):
            register_purchase(self.org, **arrived)
        self.assertEqual(self.stock_of(self.egg), D('720'))

    def test_cancelled_order_cannot_be_received(self):
        order = self.order()
        cancel_order(order, user=self.admin)
        with self.assertRaises(PurchaseError):
            register_purchase(
                self.org, supplier=self.supplier, branch=self.branch, date=self.today,
                paid=True, user=self.admin, order=order,
                lines=[Line(self.egg, self.box, D('5'), D('430'))])

    def test_reorder_groups_low_products_by_last_supplier(self):
        register_purchase(
            self.org, supplier=self.supplier, branch=self.branch, date=self.today, paid=True,
            user=self.admin, lines=[Line(self.egg, self.box, D('5'), D('430'))])
        Stock.objects.filter(product=self.egg).update(quantity=D('90'), min_quantity=D('180'))
        Stock.objects.create(organization=self.org, product=self.cheese, branch=self.branch,
                             quantity=D('1'), min_quantity=D('5'))
        known, unknown = reorder_groups(self.org, [self.branch])
        row = known['rows'][0]
        self.assertEqual(
            (known['supplier'], row['product'], row['presentation'], row['quantity'], row['cost']),
            (self.supplier, self.egg, self.box, D('5'), D('430')))
        self.assertEqual((unknown['supplier'], unknown['rows'][0]['product']), (None, self.cheese))

        create_order(self.org, supplier=self.supplier, branch=self.branch, user=self.admin,
                     lines=[Line(self.egg, self.box, D('5'), D('430'))])
        self.assertEqual([group['supplier'] for group in reorder_groups(self.org, [self.branch])],
                         [None])

    def test_an_order_too_big_for_the_inventory_is_refused(self):
        # 9 millones de cajas son 1,620 millones de piezas: no caben en el inventario.
        with self.assertRaises(PurchaseError):
            create_order(self.org, supplier=self.supplier, branch=self.branch, user=self.admin,
                         lines=[Line(self.egg, self.box, D('9000000'), D('1'))])
        self.assertEqual(PurchaseOrder.objects.count(), 0)

    def test_the_same_product_is_not_ordered_twice(self):
        self.order()
        with self.assertRaises(PurchaseError):
            self.order()
        self.assertEqual(PurchaseOrder.objects.count(), 1)

    def test_message_and_whatsapp_link(self):
        order = self.order()
        self.assertEqual(
            order_message(order),
            'Hola, le encargo para Org Matriz:\n• 5 × Caja de Huevo (180 pza)\nGracias.')
        url = whatsapp_url('722 555 0134', 'Hola & "adiós"\n')
        self.assertEqual(url, 'https://wa.me/527225550134?text=Hola%20%26%20%22adi%C3%B3s%22%0A')
        self.assertEqual(whatsapp_url('', 'Hola'), 'https://wa.me/?text=Hola')


class ReadLinesTests(PurchaseCase):
    def read(self, **row):
        row = {'product': self.egg.pk, 'presentation': self.box.pk, 'quantity': '2',
               'cost': '430', 'price': '', **row}
        return read_lines(self.org, json.dumps([row]))

    def test_reads_a_line(self):
        self.assertEqual(self.read(), [Line(self.egg, self.box, D('2'), D('430.00'))])

    def test_reads_thousands_and_comma_decimals(self):
        line = self.read(quantity='1,000', cost='$1,200.50')[0]
        self.assertEqual((line.quantity, line.cost), (D('1000'), D('1200.50')))
        self.assertEqual(self.read(cost='430,5')[0].cost, D('430.50'))

    def test_rejects_services(self):
        service = Product.objects.create(
            organization=self.org, name='Envío', price=D('50'), type='service')
        with self.assertRaises(PurchaseError):
            self.read(product=service.pk, presentation='')

    def test_rejects_what_is_not_valid(self):
        other, _ = self.foreign_org()
        theirs = Product.objects.create(organization=other, name='Ajeno', price=D('1'))
        cases = [
            {'product': theirs.pk, 'presentation': ''},
            {'product': self.cheese.pk},  # la caja es del huevo
            {'presentation': '', 'quantity': '1.5'},
            {'quantity': '0'}, {'quantity': '1e30'}, {'quantity': 'x'},
            {'cost': '0'}, {'cost': '-1'}, {'cost': 'NaN'}, {'cost': '1e30'},
            {'quantity': '999999', 'cost': '999999999'},
            {'price': '-3'}, {'product': '9' * 40},
            {'cost': '-1e40'}, {'price': '-1e40'},
        ]
        for case in cases:
            with self.subTest(case=case), self.assertRaises(PurchaseError):
                self.read(**case)
        for raw in ('', '[]', '{}', '[1]', 'no es json', '[' * 100000):
            with self.subTest(raw=raw[:10]), self.assertRaises(PurchaseError):
                read_lines(self.org, raw)
