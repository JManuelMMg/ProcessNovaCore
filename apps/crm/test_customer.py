from datetime import date, timedelta
from decimal import Decimal

from django.urls import reverse

from apps.finance.models import Invoice
from apps.inventory.models import Product
from apps.logistics.models import Order
from apps.sales.models import Sale, SaleItem
from apps.users.models import Organization

from .models import SALE_NOTE_PREFIX, Customer, Interaction, Opportunity, Segment
from .test_views import CrmViewsCase

PHONE = '722 555 0101'


def short(text, size=300):
    return text[:size]


class CustomerFormTests(CrmViewsCase):
    def post_new(self, **data):
        return self.client.post(reverse('crm:customer_create'), data)

    def test_new_form_asks_for_name_phone_segment_and_hides_the_rest(self):
        html = self.get('crm:customer_create').content.decode()
        for text in ('Nuevo cliente', 'name="name"', 'name="phone"', 'name="segment"',
                     'Más datos: correo, RFC y dirección', 'Guardar cliente'):
            self.assertIn(text, html)
        self.assertNotIn('<details class="more" open', html)

    def test_create_customer_with_name_only_opens_ficha(self):
        response = self.post_new(name='  Juana   Pérez ')
        customer = Customer.objects.get(name='Juana Pérez')
        self.assertRedirects(response, reverse('crm:customer_detail', args=[customer.pk]))
        self.assertEqual(customer.organization, self.org)

    def test_name_is_required(self):
        response = self.post_new(name='   ')
        self.assertEqual(response.status_code, 200)
        self.assertIn('Escribe el nombre', response.content.decode())
        self.assertEqual(Customer.objects.count(), 1)       # solo el de las pruebas

    def test_phone_needs_10_to_15_digits(self):
        for bad in ('123', '12345678901234567', 'abc'):
            response = self.post_new(name='Ana', phone=bad)
            self.assertEqual(response.status_code, 200, bad)
            self.assertIn('El celular lleva', response.content.decode())
        self.assertFalse(Customer.objects.filter(name='Ana').exists())
        self.assertEqual(self.post_new(name='Ana', phone='(722) 555-0101').status_code, 302)

    def test_phone_is_unique_by_digits(self):
        self.person('Juana', PHONE)
        response = self.post_new(name='Otra', phone='+52 722-555-0101')
        self.assertEqual(response.status_code, 200)
        self.assertIn('Ya tienes a Juana con ese celular', response.content.decode())
        self.assertFalse(Customer.objects.filter(name='Otra').exists())

    def test_edit_keeps_own_phone_and_prefills(self):
        a = self.person('Juana', PHONE)
        url = reverse('crm:customer_edit', args=[a.pk])
        html = self.client.get(url).content.decode()
        self.assertIn('value="Juana"', html)
        self.assertIn(f'value="{PHONE}"', html)
        response = self.client.post(url, {'name': 'Juana P.', 'phone': PHONE, 'email': 'j@example.test'})
        self.assertRedirects(response, reverse('crm:customer_detail', args=[a.pk]))
        a.refresh_from_db()
        self.assertEqual((a.name, a.email), ('Juana P.', 'j@example.test'))

    def test_more_data_opens_when_the_customer_has_it(self):
        a = self.person('Juana')
        a.rfc = 'XAXX010101000'
        a.save()
        html = self.client.get(reverse('crm:customer_edit', args=[a.pk])).content.decode()
        self.assertIn('<details class="more" open', html)

    def test_rfc_is_saved_in_capitals_and_email_is_checked(self):
        self.post_new(name='Ana', rfc='xaxx010101000')
        self.assertEqual(Customer.objects.get(name='Ana').rfc, 'XAXX010101000')
        response = self.post_new(name='Beto', email='no-es-correo')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Customer.objects.filter(name='Beto').exists())

    def test_edit_other_org_is_404(self):
        foreign = Organization.objects.create(name='Otra', rfc='XAXX010101001', razon_social='O',
                                              regimen_fiscal='601', codigo_postal='01000')
        alien = Customer.objects.create(organization=foreign, name='Ajeno')
        url = reverse('crm:customer_edit', args=[alien.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {'name': 'Hackeado'}).status_code, 404)
        alien.refresh_from_db()
        self.assertEqual(alien.name, 'Ajeno')

    def test_segment_of_another_org_is_not_accepted(self):
        foreign = Organization.objects.create(name='Otra', rfc='XAXX010101001', razon_social='O',
                                              regimen_fiscal='601', codigo_postal='01000')
        alien_segment = Segment.objects.create(organization=foreign, name='Ajeno')
        mine = Segment.objects.create(organization=self.org, name='Mayoreo')
        html = self.get('crm:customer_create').content.decode()
        self.assertIn('Mayoreo', html)
        self.assertNotIn('Ajeno', html)
        response = self.post_new(name='Ana', segment=alien_segment.pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.post_new(name='Beto', segment=mine.pk).status_code, 302)

    def test_form_values_are_escaped(self):
        a = self.person('"><script>x</script>')
        html = self.client.get(reverse('crm:customer_edit', args=[a.pk])).content.decode()
        self.assertNotIn('<script>x</script>', html)

    def test_cancel_goes_back_to_the_customers(self):
        self.assertIn(f'href="{reverse("crm:customer_list")}"', self.get('crm:customer_create').content.decode())


class CustomerDetailTests(CrmViewsCase):
    def detail(self, customer):
        return self.client.get(reverse('crm:customer_detail', args=[customer.pk]))

    def add_item(self, sale, product, quantity='2'):
        SaleItem.objects.create(organization=self.org, sale=sale, product=product, quantity=Decimal(quantity),
                                base_quantity=Decimal(quantity), unit_price=Decimal('1'))

    def test_ficha_shows_last_five_purchases_top_products_and_average(self):
        a = self.person('Doña Carmen', PHONE)
        sales = [self.sale(a, days=days, total='100') for days in range(6)]
        self.add_item(sales[-1], self.product, '3')
        response = self.detail(a)
        self.assertEqual(len(response.context['data']['recent']), 5)
        html = response.content.decode()
        self.assertIn('Últimas compras', html)
        self.assertIn('Ticket promedio', html)
        self.assertIn('$100.00', html)
        self.assertIn('Lo que más compra', html)
        self.assertIn('3 pza', html)
        self.assertIn(reverse('sales:sale_detail', args=[sales[0].pk]), html)
        self.assertNotIn(reverse('sales:sale_detail', args=[sales[-1].pk]), html)

    def test_ficha_without_purchases_has_no_errors(self):
        a = self.person('Nuevo')
        html = self.detail(a).content.decode()
        self.assertIn('Sin compras', html)
        self.assertIn('Todavía no ha comprado', html)

    def test_ficha_with_one_purchase(self):
        a = self.person('Carmen')
        self.sale(a, total='80')
        self.assertIn('$80.00', self.detail(a).content.decode())

    def test_ficha_hides_legacy_sale_notes_and_lists_real_ones_newest_first(self):
        a = self.person('Carmen')
        Interaction.objects.create(organization=self.org, customer=a, type='other',
                                   notes=f'{SALE_NOTE_PREFIX}VEN-1 - Total: $5.00')
        old = Interaction.objects.create(organization=self.org, customer=a, type='call', notes='Llamó por el pedido',
                                         created_by=self.admin)
        Interaction.objects.filter(pk=old.pk).update(created_at=self.now - timedelta(days=3))
        Interaction.objects.create(organization=self.org, customer=a, type='visit', notes='Pasó por su pedido',
                                   created_by=self.admin)
        html = self.detail(a).content.decode()
        self.assertNotIn('Venta completada', html)
        self.assertLess(html.index('Pasó por su pedido'), html.index('Llamó por el pedido'))
        for text in ('Llamada', 'Visita', 'admin'):
            self.assertIn(text, html)

    def test_manager_ficha_counts_only_own_branch(self):
        a = self.person('Carmen')
        self.sale(a, total='111.00', branch=self.branch)
        self.sale(a, total='999.00', branch=self.other)
        self.login_as('branch_manager')
        html = self.detail(a).content.decode()
        self.assertIn('$111.00', html)
        self.assertNotIn('999', html)

    def test_employee_ficha_has_no_money_no_purchases_and_no_delete(self):
        a = self.person('Carmen', PHONE)
        self.sale(a, total='123.45')
        self.login_as('employee')
        html = self.detail(a).content.decode()
        self.assertIn('Carmen', html)
        for text in ('123.45', 'Últimas compras', 'Lo que más compra', 'Ticket promedio', 'Eliminar cliente'):
            self.assertNotIn(text, html)
        self.assertIn('Notas', html)

    def test_ficha_whatsapp_link_needs_a_valid_phone(self):
        with_phone = self.person('Carmen', PHONE)
        html = self.detail(with_phone).content.decode()
        self.assertIn('href="https://wa.me/527225550101?text=Hola%20Carmen', html)
        without = self.person('Marcos')
        html = self.detail(without).content.decode()
        self.assertNotIn('wa.me', html)
        self.assertIn('Sin celular', html)

    def test_ficha_other_org_is_404(self):
        foreign = Organization.objects.create(name='Otra', rfc='XAXX010101001', razon_social='O',
                                              regimen_fiscal='601', codigo_postal='01000')
        alien = Customer.objects.create(organization=foreign, name='Ajeno')
        self.assertEqual(self.detail(alien).status_code, 404)

    def test_ficha_escapes_names_and_notes(self):
        a = self.person('<b>x</b>')
        Interaction.objects.create(organization=self.org, customer=a, type='note', notes='<script>1</script>')
        html = self.detail(a).content.decode()
        self.assertNotIn('<b>x</b>', html)
        self.assertNotIn('<script>1</script>', html)


class NoteTests(CrmViewsCase):
    def post_note(self, customer, **data):
        return self.client.post(reverse('crm:customer_note', args=[customer.pk]), data)

    def test_note_saves_type_text_and_author(self):
        a = self.person('Carmen')
        for kind in ('call', 'visit', 'note'):
            response = self.post_note(a, type=kind, notes=f' texto {kind} ')
            self.assertRedirects(response, reverse('crm:customer_detail', args=[a.pk]))
        saved = Interaction.objects.filter(customer=a).order_by('pk')
        self.assertEqual([(n.type, n.notes, n.created_by) for n in saved],
                         [(k, f'texto {k}', self.admin) for k in ('call', 'visit', 'note')])
        self.assertEqual(saved[0].organization, self.org)

    def test_note_rejects_empty_unknown_type_and_long_text(self):
        a = self.person('Carmen')
        for data in ({'type': 'call', 'notes': '  '}, {'type': 'whatsapp', 'notes': 'x'},
                     {'type': 'call', 'notes': 'x' * 2001}, {'notes': 'x'}):
            response = self.post_note(a, **data)
            self.assertRedirects(response, reverse('crm:customer_detail', args=[a.pk]))
        self.assertEqual(Interaction.objects.count(), 0)

    def test_note_other_org_is_404_and_get_is_not_allowed(self):
        foreign = Organization.objects.create(name='Otra', rfc='XAXX010101001', razon_social='O',
                                              regimen_fiscal='601', codigo_postal='01000')
        alien = Customer.objects.create(organization=foreign, name='Ajeno')
        self.assertEqual(self.post_note(alien, type='note', notes='x').status_code, 404)
        mine = self.person('Carmen')
        self.assertEqual(self.client.get(reverse('crm:customer_note', args=[mine.pk])).status_code, 405)
        self.assertEqual(Interaction.objects.count(), 0)

    def test_employee_can_write_notes(self):
        a = self.person('Carmen')
        self.login_as('employee')
        self.post_note(a, type='note', notes='Pidió factura')
        self.assertEqual(Interaction.objects.filter(customer=a).count(), 1)


class DeleteTests(CrmViewsCase):
    def delete(self, customer):
        return self.client.post(reverse('crm:customer_delete', args=[customer.pk]))

    def test_delete_is_post_only_and_keeps_the_sales(self):
        a = self.person('Carmen')
        sale = self.sale(a)
        self.assertEqual(self.client.get(reverse('crm:customer_delete', args=[a.pk])).status_code, 405)
        self.assertTrue(Customer.objects.filter(pk=a.pk).exists())
        self.assertRedirects(self.delete(a), reverse('crm:customer_list'))
        self.assertFalse(Customer.objects.filter(pk=a.pk).exists())
        sale.refresh_from_db()
        self.assertIsNone(sale.customer)

    def test_manager_can_delete(self):
        a = self.person('Carmen')
        self.login_as('branch_manager')
        self.delete(a)
        self.assertFalse(Customer.objects.filter(pk=a.pk).exists())

    def test_employee_cannot_delete(self):
        a = self.person('Carmen')
        self.login_as('employee')
        self.assertEqual(self.delete(a).status_code, 302)
        self.assertTrue(Customer.objects.filter(pk=a.pk).exists())

    def test_delete_other_org_is_404(self):
        foreign = Organization.objects.create(name='Otra', rfc='XAXX010101001', razon_social='O',
                                              regimen_fiscal='601', codigo_postal='01000')
        alien = Customer.objects.create(organization=foreign, name='Ajeno')
        self.assertEqual(self.delete(alien).status_code, 404)
        self.assertTrue(Customer.objects.filter(pk=alien.pk).exists())

    def test_delete_blocked_when_customer_has_invoices_orders_or_opportunities(self):
        with_invoice = self.person('Con factura')
        Invoice.objects.create(organization=self.org, customer=with_invoice, number='A-1', date=date.today())
        with_order = self.person('Con pedido')
        Order.objects.create(organization=self.org, customer=with_order, number='P-1')
        with_opportunity = self.person('Con trato')
        Opportunity.objects.create(organization=self.org, customer=with_opportunity, name='Trato')
        for customer in (with_invoice, with_order, with_opportunity):
            response = self.client.post(reverse('crm:customer_delete', args=[customer.pk]), follow=True)
            self.assertRedirects(response, reverse('crm:customer_detail', args=[customer.pk]))
            self.assertIn('no se puede eliminar', response.content.decode().lower())
            self.assertTrue(Customer.objects.filter(pk=customer.pk).exists())
        self.assertEqual(Invoice.objects.count(), 1)
        self.assertEqual(Order.objects.count(), 1)

    def test_ficha_delete_asks_first_and_posts(self):
        a = self.person('Carmen')
        html = self.client.get(reverse('crm:customer_detail', args=[a.pk])).content.decode()
        self.assertIn('Eliminar cliente', html)
        self.assertIn('Sus ventas se quedan guardadas, pero ya sin su nombre. No se puede deshacer.', html)
        self.assertIn(f'action="{reverse("crm:customer_delete", args=[a.pk])}"', html)
        self.assertIn('Sí, eliminarlo', html)
