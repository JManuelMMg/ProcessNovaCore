"""Pantallas de Compras: quién entra, qué ve y qué se guarda."""
import json
from datetime import timedelta
from decimal import Decimal

from django.urls import reverse

from apps.finance.models import Expense
from apps.users.models import Branch

from .models import PurchaseOrder, Stock, Supplier
from .purchasing import Line, register_purchase
from .test_purchasing import PurchaseCase

D = Decimal


class ScreenCase(PurchaseCase):
    """Dos sucursales: Matriz (la del administrador) y La Loma."""

    def setUp(self):
        super().setUp()
        self.loma = Branch.objects.create(organization=self.org, name='La Loma')

    def buy(self, boxes='1', cost='430', paid=True, branch=None, supplier=None, date=None):
        return register_purchase(
            self.org, supplier=supplier or self.supplier, branch=branch or self.branch,
            date=date or self.today, paid=paid, user=self.admin,
            lines=[Line(self.egg, self.box, D(boxes), D(cost))])

    def form_data(self, **fields):
        data = {
            'supplier': self.supplier.pk, 'new_supplier': '', 'branch': self.branch.pk,
            'date': self.today.isoformat(), 'notes': '', 'paid': 'yes', 'client_key': 'clave-1',
            'lines': json.dumps([{
                'product': self.egg.pk, 'presentation': self.box.pk,
                'quantity': '5', 'cost': '430', 'price': ''}]),
        }
        return {**data, **fields}

    def manager_in(self, branch):
        manager = self.make_user('encargado', 'branch_manager')
        manager.membership.branch = branch
        manager.membership.save()
        self.client.force_login(manager)
        return manager


class PurchaseAccessTests(ScreenCase):
    def test_menu_shows_purchases_to_admin_but_not_to_employee(self):
        link = f'href="{reverse("purchases:list")}"'
        self.assertContains(self.client.get(reverse('purchases:list')), link)
        self.client.force_login(self.make_user('cajero', 'employee'))
        self.assertNotContains(self.client.get(reverse('inventory:product_list')), link)

    def test_employee_cannot_see_or_record_purchases(self):
        purchase = self.buy(paid=False)
        self.client.force_login(self.make_user('cajero', 'employee'))
        for url in (reverse('purchases:list'), reverse('purchases:new')):
            self.assertRedirects(self.client.get(url), reverse('dashboard'),
                                 fetch_redirect_response=False)
        self.client.post(reverse('purchases:new'), self.form_data())
        self.client.post(reverse('purchases:pay', args=[purchase.pk]))
        self.client.post(reverse('purchases:void', args=[purchase.pk]), {'reason': 'x'})
        purchase.refresh_from_db()
        self.assertEqual(PurchaseOrder.objects.count(), 1)
        self.assertEqual((purchase.paid_on, purchase.cancelled_at), (None, None))


class PurchaseListTests(ScreenCase):
    def test_month_totals_and_debt_from_earlier_months(self):
        old = self.today.replace(day=1) - timedelta(days=1)
        self.buy(cost='100', paid=False, date=old)
        self.buy(cost='430')
        self.buy(cost='200', paid=False, branch=self.loma)
        context = self.client.get(reverse('purchases:list')).context
        self.assertEqual((context['bought'], context['bought_count']), (D('630.00'), 2))
        self.assertEqual((context['owed'], context['owed_count']), (D('300.00'), 2))
        self.assertEqual(len(context['rows']), 3)

        context = self.client.get(f'{reverse("purchases:list")}?sucursal={self.loma.pk}').context
        self.assertEqual((context['bought'], context['owed']), (D('200.00'), D('200.00')))

    def test_manager_sees_only_their_branch(self):
        here = self.buy(cost='200', paid=False, branch=self.loma)
        there = self.buy(cost='430', paid=False)
        self.manager_in(self.loma)
        response = self.client.get(f'{reverse("purchases:list")}?sucursal={self.branch.pk}')
        self.assertContains(response, here.number)
        self.assertNotContains(response, there.number)
        self.assertEqual(response.context['owed'], D('200.00'))
        self.assertEqual(
            self.client.post(reverse('purchases:pay', args=[there.pk])).status_code, 404)
        self.assertEqual(
            self.client.post(reverse('purchases:void', args=[there.pk]),
                             {'reason': 'x'}).status_code, 404)

    def test_pay_and_void_from_the_list(self):
        purchase = self.buy(paid=False)
        self.client.post(reverse('purchases:pay', args=[purchase.pk]))
        purchase.refresh_from_db()
        self.assertEqual(purchase.paid_on, self.today)

        self.client.post(reverse('purchases:void', args=[purchase.pk]), {'reason': 'Repetida'})
        response = self.client.get(reverse('purchases:list'))
        self.assertContains(response, 'Repetida')
        self.assertEqual(response.context['bought'], 0)
        self.assertIsNotNone(Expense.objects.get().cancelled_at)

    def test_refusals_are_shown_as_messages(self):
        purchase = self.buy()
        response = self.client.post(
            reverse('purchases:void', args=[purchase.pk]), {'reason': ''}, follow=True)
        self.assertContains(response, 'Escribe por qué se anula.')
        response = self.client.post(reverse('purchases:pay', args=[purchase.pk]), follow=True)
        self.assertContains(response, 'Ya estaba pagada.')

    def test_another_company_purchase_is_not_found(self):
        other, branch = self.foreign_org()
        theirs = PurchaseOrder.objects.create(
            organization=other, branch=branch, number='C-00001', status='received',
            date=self.today, supplier=Supplier.objects.create(organization=other, name='Ajeno'))
        self.assertEqual(
            self.client.post(reverse('purchases:pay', args=[theirs.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse('purchases:list')), 'Ajeno')


class PurchaseCaptureTests(ScreenCase):
    def post(self, **fields):
        return self.client.post(reverse('purchases:new'), self.form_data(**fields))

    def test_capture_screen_offers_only_own_physical_products_and_suppliers(self):
        other, _ = self.foreign_org()
        Supplier.objects.create(organization=other, name='Proveedor ajeno')
        self.cheese.type = 'service'
        self.cheese.save()
        response = self.client.get(reverse('purchases:new'))
        self.assertNotContains(response, 'Proveedor ajeno')
        names = [item['name'] for item in response.context['products']]
        self.assertIn('Huevo', names)
        self.assertNotIn('Queso', names)

    def test_capture_saves_and_returns_to_the_list(self):
        response = self.post(notes='Folio 4471')
        self.assertRedirects(response, reverse('purchases:list') + f'?mes={self.today:%Y-%m}')
        purchase = PurchaseOrder.objects.get()
        self.assertEqual(
            (purchase.total, purchase.notes, purchase.branch), (D('2150.00'), 'Folio 4471',
                                                                self.branch))
        self.assertEqual(self.stock_of(self.egg), D('900'))

    def test_sending_twice_saves_once(self):
        self.post()
        response = self.client.post(
            reverse('purchases:new'), self.form_data(), follow=True)
        self.assertContains(response, 'ya estaba guardada')
        self.assertEqual(PurchaseOrder.objects.count(), 1)
        self.assertEqual(self.stock_of(self.egg), D('900'))

    def test_new_supplier_from_the_capture(self):
        self.post(supplier='new', new_supplier='  El Costal ')
        self.assertEqual(PurchaseOrder.objects.get().supplier.name, 'El Costal')
        self.post(supplier='new', new_supplier='el costal', client_key='clave-2')
        self.assertEqual(Supplier.objects.filter(name__iexact='el costal').count(), 1)

    def test_an_error_keeps_what_was_typed_and_saves_nothing(self):
        lines = json.dumps([{'product': self.egg.pk, 'presentation': self.box.pk,
                             'quantity': '5', 'cost': '', 'price': ''}])
        response = self.post(supplier='new', new_supplier='Nuevo', lines=lines)
        self.assertContains(response, 'Escribe el costo de Huevo.')
        self.assertEqual(response.context['lines'][0]['quantity'], '5')
        self.assertFalse(PurchaseOrder.objects.exists())
        self.assertFalse(Supplier.objects.filter(name='Nuevo').exists())

    def test_rejects_missing_or_foreign_choices(self):
        other, branch = self.foreign_org()
        theirs = Supplier.objects.create(organization=other, name='Ajeno')
        for fields in ({'supplier': theirs.pk}, {'supplier': ''}, {'supplier': 'new'},
                       {'branch': branch.pk}, {'date': 'ayer'}, {'paid': ''},
                       {'lines': 'x'}, {'order': '999'}):
            with self.subTest(fields=fields):
                response = self.post(**fields)
                self.assertEqual(response.status_code, 200)
                self.assertFalse(PurchaseOrder.objects.exists())

    def test_manager_always_records_in_their_branch(self):
        self.manager_in(self.loma)
        self.post(branch=self.branch.pk)
        self.assertEqual(PurchaseOrder.objects.get().branch, self.loma)

    def test_names_cannot_break_the_page_data(self):
        self.egg.name = '</script><b>"Huevo"</b>'
        self.egg.save()
        response = self.client.get(reverse('purchases:new'))
        self.assertNotContains(response, '</script><b>')


class SupplierTests(ScreenCase):
    def post(self, pk=None, **fields):
        url = reverse('purchases:supplier_edit', args=[pk]) if pk else reverse('purchases:suppliers')
        return self.client.post(url, {
            'name': '', 'contact_name': '', 'mobile': '', 'payment_terms': '', **fields})

    def row(self):
        return self.client.get(reverse('purchases:suppliers')).context['rows'][0]

    def test_add_and_correct_a_supplier(self):
        self.post(name='El Costal', contact_name='Beto', mobile='722 555 0102')
        supplier = Supplier.objects.get(name='El Costal')
        self.assertEqual((supplier.organization, supplier.mobile), (self.org, '722 555 0102'))
        url = reverse('purchases:supplier_edit', args=[supplier.pk])
        self.assertContains(self.client.get(url), 'value="Beto"')
        self.post(supplier.pk, name='El Costal 2')
        supplier.refresh_from_db()
        self.assertEqual((supplier.name, supplier.contact_name), ('El Costal 2', ''))

    def test_rejects_repeated_name_and_bad_number(self):
        for fields in ({'name': 'del valle'}, {'name': 'Otro', 'mobile': '123'},
                       {'name': 'Otro', 'mobile': 'mi compadre'}, {}):
            with self.subTest(fields=fields):
                self.assertEqual(self.post(**fields).status_code, 200)
        self.assertEqual(Supplier.objects.count(), 1)

    def test_totals_per_supplier_follow_the_branch(self):
        self.buy(cost='430', paid=False)
        self.buy(cost='200', branch=self.loma)
        self.buy(cost='100', paid=False, date=self.today.replace(day=1) - timedelta(days=1))
        row = self.row()
        self.assertEqual((row['bought'], row['owed']), (D('630.00'), D('530.00')))
        self.manager_in(self.loma)
        row = self.row()
        self.assertEqual((row['bought'], row['owed']), (D('200.00'), 0))

    def test_another_company_supplier_is_not_reachable(self):
        other, _ = self.foreign_org()
        theirs = Supplier.objects.create(organization=other, name='Proveedor ajeno')
        self.assertNotContains(
            self.client.get(reverse('purchases:suppliers')), 'Proveedor ajeno')
        self.assertEqual(self.post(theirs.pk, name='Mío').status_code, 404)

    def test_employee_is_kept_out(self):
        self.client.force_login(self.make_user('cajero', 'employee'))
        self.post(name='Nuevo')
        self.assertFalse(Supplier.objects.filter(name='Nuevo').exists())


class ReorderTests(ScreenCase):
    """Se compraron 5 cajas a Del Valle y ya solo quedan 90 huevos de un mínimo de 180."""

    def setUp(self):
        super().setUp()
        self.buy(boxes='5')
        Stock.objects.filter(product=self.egg, branch=self.branch).update(
            quantity=D('90'), min_quantity=D('180'))
        self.supplier.mobile = '722 555 0134'
        self.supplier.save()

    def order(self, quantity='4', follow=False, **fields):
        data = {'branch': self.branch.pk, 'supplier': self.supplier.pk,
                f'qty_{self.egg.pk}': quantity, **fields}
        return self.client.post(reverse('purchases:order_create'), data, follow=follow)

    def sent(self):
        return PurchaseOrder.objects.filter(status='sent')

    def test_lists_low_products_and_counts_them_on_the_tab(self):
        response = self.client.get(reverse('purchases:reorder'))
        self.assertContains(response, 'Del Valle')
        self.assertContains(response, 'Quedan 90 pza · mínimo 180')
        self.assertContains(self.client.get(reverse('purchases:list')), 'Por pedir (1)')

    def test_order_is_saved_and_shows_the_whatsapp_link(self):
        response = self.order(follow=True)
        order = self.sent().get()
        self.assertEqual((order.total, order.items.get().quantity), (D('1720.00'), D('4')))
        self.assertContains(response, 'https://wa.me/527225550134?text=')
        self.assertContains(response, '4 × Caja de Huevo (180 pza)')
        self.assertEqual(self.stock_of(self.egg), D('90'))
        self.assertEqual(Expense.objects.count(), 1)
        self.assertEqual(response.context['reorder_count'], 0)

    def test_refuses_empty_wrong_or_repeated_orders(self):
        for quantity, message in (('0', 'Pon al menos una cantidad'), ('', 'Pon al menos'),
                                  ('x', 'Escribe una cantidad'), ('1.5', 'enteras')):
            with self.subTest(quantity=quantity):
                self.assertContains(self.order(quantity, follow=True), message)
                self.assertFalse(self.sent().exists())
        self.order()
        self.assertContains(self.order(follow=True), 'Esa lista ya cambió')
        self.assertEqual(self.sent().count(), 1)

    def test_receiving_the_order_fills_the_capture(self):
        self.order()
        order = self.sent().get()
        url = f'{reverse("purchases:new")}?pedido={order.pk}'
        self.assertEqual(self.client.get(url).context['lines'], [{
            'product': str(self.egg.pk), 'presentation': str(self.box.pk),
            'quantity': '4', 'cost': '430.00', 'price': ''}])
        self.client.post(reverse('purchases:new'), self.form_data(
            order=order.pk, lines=json.dumps([{
                'product': self.egg.pk, 'presentation': self.box.pk,
                'quantity': '4', 'cost': '440', 'price': ''}])))
        order.refresh_from_db()
        self.assertEqual((order.status, order.total), ('received', D('1760.00')))
        self.assertEqual((PurchaseOrder.objects.count(), self.stock_of(self.egg)), (2, D('810')))
        self.assertRedirects(self.client.get(url), reverse('purchases:list')
                             + f'?mes={self.today:%Y-%m}')

    def test_cancelling_brings_the_product_back(self):
        self.order()
        order = self.sent().get()
        self.assertContains(self.client.get(reverse('purchases:reorder')), 'Ya llegó')
        self.client.post(reverse('purchases:order_cancel', args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual(order.status, 'cancelled')
        response = self.client.get(reverse('purchases:reorder'))
        self.assertNotContains(response, 'Ya llegó')
        self.assertEqual(response.context['reorder_count'], 1)

    def test_manager_of_another_branch_cannot_touch_the_order(self):
        self.order()
        order = self.sent().get()
        self.manager_in(self.loma)
        self.assertNotContains(self.client.get(reverse('purchases:reorder')), 'Ya llegó')
        self.assertEqual(self.client.post(
            reverse('purchases:order_cancel', args=[order.pk])).status_code, 404)
        self.client.post(reverse('purchases:new'), self.form_data(order=order.pk))
        order.refresh_from_db()
        self.assertEqual(order.status, 'sent')
        Stock.objects.filter(product=self.egg, branch=self.branch).update(quantity=D('0'))
        order.status = 'cancelled'
        order.save()
        self.order()
        self.assertFalse(self.sent().exists())

    def test_product_never_bought_has_no_supplier_to_message(self):
        Stock.objects.create(organization=self.org, product=self.cheese, branch=self.loma,
                             quantity=D('1'), min_quantity=D('5'))
        response = self.client.get(f'{reverse("purchases:reorder")}?sucursal={self.loma.pk}')
        self.assertContains(response, 'Todavía sin proveedor')
        self.assertNotContains(response, 'Mandar pedido')

    def test_employee_is_kept_out(self):
        self.client.force_login(self.make_user('cajero', 'employee'))
        self.order()
        self.assertFalse(self.sent().exists())


class PurchaseExpenseTests(ScreenCase):
    def test_finance_shows_the_purchase_expense_but_cannot_change_it(self):
        self.buy()
        expense = Expense.objects.get()
        response = self.client.get(reverse('finance:expense_list'))
        self.assertContains(response, 'De una compra')
        void_url = reverse('finance:expense_void', args=[expense.pk])
        self.assertNotContains(response, void_url)
        edit_url = reverse('finance:expense_edit', args=[expense.pk])
        self.assertEqual(self.client.get(edit_url).status_code, 404)
        self.assertEqual(self.client.post(void_url, {'reason': 'x'}).status_code, 404)
        expense.refresh_from_db()
        self.assertIsNone(expense.cancelled_at)
