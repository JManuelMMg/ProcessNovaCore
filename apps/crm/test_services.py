from apps.users.testing import TenantTestCase
from core.permissions import has_permission

from .models import Interaction


class DataAndPermissionsTests(TenantTestCase):
    def test_paid_sale_no_longer_creates_a_note(self):
        sale = self.paid_sale()
        sale.customer = self.customer
        sale.status = 'draft'
        sale.save()
        sale.status = 'paid'
        sale.save()
        self.assertEqual(Interaction.objects.count(), 0)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.total_orders, 1)

    def test_permissions(self):
        manager = self.make_user('manager', 'branch_manager')
        employee = self.make_user('employee', 'employee')
        for module in ('crm_amounts', 'crm_delete'):
            self.assertTrue(has_permission(self.admin, module))
            self.assertTrue(has_permission(manager, module))
            self.assertFalse(has_permission(employee, module))
        for user in (self.admin, manager, employee):
            self.assertTrue(has_permission(user, 'crm'))

    def test_new_note_types_exist(self):
        types = dict(Interaction.INTERACTION_TYPE_CHOICES)
        self.assertEqual((types['visit'], types['whatsapp'], types['note']),
                         ('Visita', 'WhatsApp', 'Nota'))


# ---------------------------------------------------------------------------
# Consultas de clientes
# ---------------------------------------------------------------------------
from datetime import timedelta
from decimal import Decimal

from django.test import RequestFactory
from django.utils import timezone

from apps.sales.models import Sale, SaleItem
from apps.users.models import Branch

from . import services
from .models import SALE_NOTE_PREFIX, Customer, Segment
from .services import Scope


class ServicesTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        self.other = Branch.objects.create(organization=self.org, name='La Loma')
        self.today = timezone.localdate()
        self.now = timezone.now()

    def scope(self, branch=None, restricted=False, amounts=True):
        return Scope(self.org, restricted, branch, [self.branch, self.other], amounts, self.today)

    def customer_named(self, name, phone='', segment=None):
        return Customer.objects.create(organization=self.org, name=name, phone=phone, segment=segment)

    def sale(self, customer, days=0, total='100', branch=None, status='paid'):
        sale = Sale.objects.create(
            organization=self.org, branch=branch or self.branch, customer=customer,
            created_by=self.admin, status=status, total=Decimal(total),
        )
        Sale.objects.filter(pk=sale.pk).update(created_at=self.now - timedelta(days=days))
        sale.refresh_from_db()
        return sale

    def note(self, customer, type_='whatsapp', days=0):
        item = Interaction.objects.create(organization=self.org, customer=customer, type=type_, notes='x')
        Interaction.objects.filter(pk=item.pk).update(created_at=self.now - timedelta(days=days))

    def row(self, rows, customer):
        return next(r for r in rows if r.customer.pk == customer.pk)

    # --- ventas, 90 días y sucursales ---
    def test_rows_count_only_paid_sales_of_last_90_days(self):
        a = self.customer_named('A')
        self.sale(a, days=0, total='100')
        self.sale(a, days=100, total='200')          # fuera de los 90 días
        self.sale(a, days=1, total='500', status='cancelled')
        row = self.row(services.customer_rows(self.scope()), a)
        self.assertEqual((row.spent, row.orders, row.days, row.last), (Decimal('100'), 1, 0, self.today))

    def test_last_purchase_is_company_wide_but_money_is_branch_only(self):
        a = self.customer_named('A')
        self.sale(a, days=5, total='300', branch=self.other)
        here = self.row(services.customer_rows(self.scope(self.branch, restricted=True)), a)
        self.assertEqual((here.spent, here.orders, here.days), (0, 0, 5))
        there = self.row(services.customer_rows(self.scope(self.other, restricted=True)), a)
        self.assertEqual((there.spent, there.orders), (Decimal('300'), 1))
        self.assertEqual(there.branch_names, ['La Loma'])

    def test_admin_branch_filter_keeps_only_buyers(self):
        a = self.customer_named('A')
        b = self.customer_named('B')
        self.sale(a, branch=self.other)
        names = lambda scope: [r.customer.name for r in services.customer_rows(scope)]
        self.assertEqual(names(self.scope(self.other)), ['A'])
        self.assertEqual(names(self.scope(self.other, restricted=True)), ['A', 'B', 'Cliente'])
        self.assertEqual(names(self.scope()), ['A', 'B', 'Cliente'])
        self.assertIsNotNone(b)

    def test_customers_of_other_organizations_are_never_listed(self):
        from apps.users.models import Organization
        foreign = Organization.objects.create(name='Otra', rfc='XAXX010101001', razon_social='O',
                                              regimen_fiscal='601', codigo_postal='01000')
        Customer.objects.create(organization=foreign, name='Ajeno')
        self.assertEqual([r.customer.name for r in services.customer_rows(self.scope())], ['Cliente'])

    def test_one_customer_row(self):
        a = self.customer_named('A')
        self.customer_named('B')
        self.sale(a, total='80')
        rows = services.customer_rows(self.scope(), only=a)
        self.assertEqual([(r.customer.name, r.spent) for r in rows], [('A', Decimal('80'))])

    # --- búsqueda, tarjetas y chips ---
    def test_search_matches_name_without_accents_and_phone_by_digits(self):
        jose = self.customer_named('José Pérez', '722 555 0101')
        ana = self.customer_named('Ana', '(55) 1234-5678')
        rows = services.customer_rows(self.scope())
        found = lambda q: [r.customer.pk for r in services.search_rows(rows, q)]
        self.assertEqual(found('jose'), [jose.pk])
        self.assertEqual(found('55501'), [jose.pk])
        self.assertEqual(found('(55) 1234'), [ana.pk])
        self.assertEqual(found('12'), [])          # con menos de 3 dígitos no busca celular
        self.assertEqual(len(found('')), 3)

    def test_search_by_segment(self):
        seg = Segment.objects.create(organization=self.org, name='Mayoreo')
        a = self.customer_named('A', segment=seg)
        rows = services.customer_rows(self.scope())
        pks = lambda key: sorted(r.customer.name for r in services.search_rows(rows, segment=key))
        self.assertEqual(pks(str(seg.pk)), ['A'])
        self.assertEqual(pks('sin'), ['Cliente'])
        self.assertEqual(len(pks('')), 2)
        self.assertIsNotNone(a)

    def test_kpis_and_chips_counts(self):
        seg = Segment.objects.create(organization=self.org, name='Mayoreo')
        a = self.customer_named('A', segment=seg)
        b = self.customer_named('B')
        self.sale(a, days=3)
        self.sale(b, days=40)
        rows = services.customer_rows(self.scope())
        self.assertEqual(services.kpis(rows), {'active': 1, 'total': 3, 'gone': 1})
        chips = services.segment_chips(rows, Segment.objects.for_org(self.org))
        self.assertEqual(chips, [('Todos', '', 3), ('Mayoreo', str(seg.pk), 1), ('Sin segmento', 'sin', 2)])

    # --- sin venir ---
    def test_gone_rows_skip_never_bought_and_snoozed(self):
        a = self.customer_named('A'); self.sale(a, days=40)
        e = self.customer_named('E'); self.sale(e, days=45); self.note(e, days=9)   # ya pasaron 7 días
        d = self.customer_named('D'); self.sale(d, days=50); self.note(d, days=2)   # escondido
        b = self.customer_named('B'); self.sale(b, days=10)
        self.customer_named('C')                                                   # nunca compró
        rows = services.customer_rows(self.scope())
        gone = services.gone_rows(rows, 30, self.now)
        self.assertEqual([r.customer.name for r in gone], ['E', 'A'])
        self.assertEqual(services.gone_count(rows, self.now), 2)
        self.assertEqual([r.customer.name for r in services.gone_rows(rows, 15, self.now)], ['E', 'A'])
        self.assertEqual([r.customer.name for r in services.gone_rows(rows, 60, self.now)], [])
        self.assertIsNotNone(b)

    def test_only_whatsapp_notes_snooze(self):
        a = self.customer_named('A'); self.sale(a, days=40); self.note(a, 'call', days=1)
        rows = services.customer_rows(self.scope())
        self.assertEqual(len(services.gone_rows(rows, 30, self.now)), 1)

    # --- segmentos ---
    def test_segment_rows_totals(self):
        seg = Segment.objects.create(organization=self.org, name='Mayoreo')
        a = self.customer_named('A', segment=seg); self.sale(a, total='70')
        b = self.customer_named('B'); self.sale(b, total='30')
        rows = services.customer_rows(self.scope())
        data = services.segment_rows(rows, Segment.objects.for_org(self.org))
        self.assertEqual([(d['segment'], d['customers'], d['spent']) for d in data],
                         [(seg, 1, Decimal('70')), (None, 2, Decimal('30'))])

    # --- ficha ---
    def test_ficha_recent_top_and_average(self):
        a = self.customer_named('A')
        for days in range(6):
            sale = self.sale(a, days=days, total='100')
        SaleItem.objects.create(organization=self.org, sale=sale, product=self.product, quantity=2,
                                base_quantity=Decimal('2.000'), unit_price=Decimal('50'))
        data = services.ficha(self.scope(), a)
        self.assertEqual(len(data['recent']), 5)
        self.assertEqual(data['recent'][0].created_at.date(), (self.now - timedelta(days=0)).date())
        self.assertEqual(data['orders'], 6)
        self.assertEqual(data['average'], Decimal('100'))
        self.assertEqual(data['top'], [('Producto', '2 pza')])

    def test_ficha_with_one_sale_or_none(self):
        a = self.customer_named('A')
        self.assertEqual(services.ficha(self.scope(), a)['average'], None)
        self.sale(a, total='80')
        self.assertEqual(services.ficha(self.scope(), a)['average'], Decimal('80'))

    def test_ficha_hidden_without_amounts(self):
        a = self.customer_named('A'); self.sale(a)
        data = services.ficha(self.scope(amounts=False), a)
        self.assertEqual((data['recent'], data['top'], data['orders'], data['average']), ([], [], 0, None))

    def test_ficha_counts_only_visible_branch(self):
        a = self.customer_named('A')
        self.sale(a, total='100', branch=self.branch)
        self.sale(a, total='900', branch=self.other)
        data = services.ficha(self.scope(self.branch, restricted=True), a)
        self.assertEqual((data['orders'], data['average']), (1, Decimal('100')))

    # --- celulares y textos ---
    def test_find_by_phone_compares_digits_and_excludes_self(self):
        a = self.customer_named('A', '722 555 0101')
        self.assertEqual(services.find_by_phone(self.org, '(722) 555-0101'), a)
        self.assertEqual(services.find_by_phone(self.org, '+52 722 555 0101'), a)
        self.assertIsNone(services.find_by_phone(self.org, '722 555 0101', exclude_pk=a.pk))
        self.assertIsNone(services.find_by_phone(self.org, ''))
        self.assertIsNone(services.find_by_phone(self.org, '722 555 0199'))

    def test_phone_ok(self):
        for good in ('722 555 0101', '+52 722 555 0101', '(722) 555-0101'):
            self.assertTrue(services.phone_ok(good), good)
        for bad in ('', '555', '12345678901234567'):
            self.assertFalse(services.phone_ok(bad), bad)

    def test_whatsapp_text_names_customer_and_organization(self):
        a = self.customer_named('Doña Carmen')
        self.assertEqual(
            services.whatsapp_text(a, self.org),
            'Hola Doña Carmen, te saludamos de Org. Hace rato no te vemos por aquí, '
            '¿te ayudamos con algo? Aquí te esperamos.')

    def test_ago_text(self):
        self.assertEqual([services.ago_text(d) for d in (None, 0, 1, 7)],
                         ['sin compras', 'hoy', 'ayer', 'hace 7 días'])

    def test_legacy_sale_notes_are_recognized(self):
        self.assertTrue(f'{SALE_NOTE_PREFIX}VEN-1'.startswith(SALE_NOTE_PREFIX))

    # --- alcance según el rol ---
    def request_for(self, user, query=''):
        request = RequestFactory().get('/crm/' + query)
        request.user = user
        request.organization = self.org
        return request

    def test_scope_for_admin_reads_a_valid_branch(self):
        scope = Scope.from_request(self.request_for(self.admin, f'?sucursal={self.other.pk}'))
        self.assertEqual((scope.restricted, scope.branch, scope.show_amounts), (False, self.other, True))
        self.assertEqual(scope.filter_branch, self.other)
        self.assertEqual(len(scope.branches), 2)

    def test_scope_ignores_branch_of_another_organization(self):
        from apps.users.models import Organization
        foreign = Organization.objects.create(name='Otra', rfc='XAXX010101001', razon_social='O',
                                              regimen_fiscal='601', codigo_postal='01000')
        alien = Branch.objects.create(organization=foreign, name='Ajena')
        for wanted in (alien.pk, 'x', ''):
            scope = Scope.from_request(self.request_for(self.admin, f'?sucursal={wanted}'))
            self.assertIsNone(scope.branch)

    def test_scope_for_manager_and_employee(self):
        manager = self.make_user('manager', 'branch_manager')
        employee = self.make_user('employee', 'employee')
        m = Scope.from_request(self.request_for(manager, f'?sucursal={self.other.pk}'))
        self.assertEqual((m.restricted, m.branch, m.show_amounts, m.filter_branch, m.branches),
                         (True, self.branch, True, None, []))
        e = Scope.from_request(self.request_for(employee))
        self.assertEqual((e.restricted, e.show_amounts), (True, False))

    def test_favorites_pick_two_most_bought_products_per_customer(self):
        from apps.inventory.models import Product
        eggs = Product.objects.create(organization=self.org, name='Huevo', price=Decimal('30'))
        milk = Product.objects.create(organization=self.org, name='Leche', price=Decimal('27'))
        a = self.customer_named('A')
        b = self.customer_named('B')
        for days, products in ((1, [eggs, milk]), (2, [eggs]), (3, [eggs, milk, self.product])):
            sale = self.sale(a, days=days)
            for product in products:
                SaleItem.objects.create(organization=self.org, sale=sale, product=product, quantity=1,
                                        base_quantity=Decimal('1'), unit_price=Decimal('1'))
        self.sale(b, days=1)
        favorites = services.favorites(self.scope(), [a, b])
        self.assertEqual(favorites[a.pk], ['Huevo', 'Leche'])
        self.assertNotIn(b.pk, favorites)
        self.assertEqual(services.favorites(self.scope(amounts=False), [a]), {})
