"""Consultas de Clientes: última compra, comprado en 90 días, «Sin venir» y la ficha.

Todo sale de las ventas pagadas (`Sale.status == 'paid'`), no de los totales guardados en
`Customer`, porque esos no saben de sucursales. Las fechas (última compra, 30 días, sin venir)
son de toda la empresa; los montos, de la sucursal que se mira (`Scope.branch`). Son pocas
consultas simples y el filtrado de texto se hace en Python para ignorar acentos.
"""
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Count, Max, Sum
from django.utils import timezone

from apps.finance.scope import visible_branch
from apps.inventory.units import format_quantity
from apps.sales.models import Sale, SaleItem
from apps.users.models import Branch
from core.permissions import has_permission

from .models import Customer, Interaction

ACTIVE_DAYS = 30
SPENT_DAYS = 90
GONE_CHOICES = (15, 30, 60)
SNOOZE_DAYS = 7
LIST_LIMIT = 100
NOTE_DEDUP_SECONDS = 10
WHATSAPP_NOTE = 'Se le escribió desde «Sin venir».'
POS_LIMIT = 5
POS_MIN_CHARS = 2


# ---------------------------------------------------------------------------
# Textos y celulares
# ---------------------------------------------------------------------------
def digits(text):
    return re.sub(r'\D', '', text or '')


def fold(text):
    """Minúsculas y sin acentos: «José» y «jose» son lo mismo al buscar."""
    plain = unicodedata.normalize('NFD', (text or '').lower())
    return ''.join(char for char in plain if not unicodedata.combining(char))


def phone_ok(phone):
    """Un celular que sirve para WhatsApp: de 10 a 15 dígitos, con lada."""
    return 10 <= len(digits(phone)) <= 15


can_whatsapp = phone_ok


def find_by_phone(organization, phone, exclude_pk=None):
    """El cliente de la empresa con ese celular (se comparan los últimos 10 dígitos)."""
    wanted = digits(phone)[-10:]
    if not wanted:
        return None
    for customer in Customer.objects.for_org(organization).exclude(phone='').exclude(pk=exclude_pk):
        if digits(customer.phone)[-10:] == wanted:
            return customer
    return None


def ago_text(days):
    if days is None:
        return 'sin compras'
    if days == 0:
        return 'hoy'
    return 'ayer' if days == 1 else f'hace {days} días'


def greeting_text(customer, organization):
    return f'Hola {customer.name}, te saludamos de {organization.name}.'


def whatsapp_text(customer, organization):
    return (f'Hola {customer.name}, te saludamos de {organization.name}. Hace rato no te vemos '
            'por aquí, ¿te ayudamos con algo? Aquí te esperamos.')


# ---------------------------------------------------------------------------
# Qué ve cada quien
# ---------------------------------------------------------------------------
@dataclass
class Scope:
    """Empresa, sucursal de los montos y si se pueden ver."""

    organization: object
    restricted: bool        # encargado y empleado: montos solo de su sucursal
    branch: object          # sucursal de los montos; None = todas
    branches: list          # las que el administrador puede elegir
    show_amounts: bool
    today: date

    @classmethod
    def from_request(cls, request):
        organization = request.organization
        restricted, branch = visible_branch(request.user, organization)
        branches = []
        if not restricted:
            branches = list(Branch.objects.for_org(organization).filter(is_active=True)
                            .order_by('-is_main', 'name'))
            wanted = request.GET.get('sucursal')
            branch = next((item for item in branches if str(item.pk) == wanted), None)
        return cls(organization, restricted, branch, branches,
                   has_permission(request.user, 'crm_amounts'), timezone.localdate())

    @property
    def query(self):
        """`sucursal=N` para conservar la sucursal elegida al cambiar de pestaña."""
        return f'sucursal={self.filter_branch.pk}' if self.filter_branch else ''

    @property
    def filter_branch(self):
        """La sucursal que eligió el administrador: deja solo a quienes compraron ahí."""
        return None if self.restricted else self.branch


@dataclass
class Row:
    customer: object
    last: date | None = None
    days: int | None = None
    spent: Decimal = Decimal('0')
    orders: int = 0
    branch_names: list = field(default_factory=list)

    @property
    def ago(self):
        return ago_text(self.days)

    @property
    def gone(self):
        return self.days is not None and self.days >= ACTIVE_DAYS


def _paid(organization):
    return Sale.objects.for_org(organization).filter(status='paid', customer__isnull=False)


def customer_rows(scope, only=None):
    """Un `Row` por cliente (o solo por `only`), ordenados por nombre sin acentos."""
    paid = _paid(scope.organization)
    customers = Customer.objects.for_org(scope.organization).select_related('segment')
    if only is not None:
        paid = paid.filter(customer=only)
        customers = customers.filter(pk=only.pk)

    last = {item['customer_id']: item['last']
            for item in paid.values('customer_id').annotate(last=Max('created_at')).order_by()}

    recent = paid.filter(created_at__gte=timezone.now() - timedelta(days=SPENT_DAYS))
    if scope.branch is not None:
        recent = recent.filter(branch=scope.branch)
    money = {item['customer_id']: item for item in recent.values('customer_id').annotate(
        spent=Sum('total'), orders=Count('id')).order_by()}

    places = {}
    for item in paid.filter(branch__isnull=False).values('customer_id', 'branch__name').distinct().order_by():
        places.setdefault(item['customer_id'], []).append(item['branch__name'])

    buyers = None
    if scope.filter_branch is not None:
        buyers = set(paid.filter(branch=scope.filter_branch).values_list('customer_id', flat=True))

    rows = []
    for customer in customers:
        if buyers is not None and only is None and customer.pk not in buyers:
            continue
        moment = last.get(customer.pk)
        day = timezone.localtime(moment).date() if moment else None
        rows.append(Row(
            customer=customer, last=day,
            days=max(0, (scope.today - day).days) if day else None,
            spent=money.get(customer.pk, {}).get('spent') or Decimal('0'),
            orders=money.get(customer.pk, {}).get('orders') or 0,
            branch_names=sorted(places.get(customer.pk, [])),
        ))
    rows.sort(key=lambda row: fold(row.customer.name))
    return rows


# ---------------------------------------------------------------------------
# Filtros, tarjetas y chips
# ---------------------------------------------------------------------------
def search_rows(rows, q='', segment=''):
    """`q`: nombre sin acentos o, con 3 dígitos o más, el celular. `segment`: '', 'sin' o un id."""
    needle, wanted = fold((q or '').strip()), digits(q)
    result = []
    for row in rows:
        customer = row.customer
        if segment == 'sin' and customer.segment_id is not None:
            continue
        if segment not in ('', 'sin') and str(customer.segment_id) != str(segment):
            continue
        if needle and needle not in fold(customer.name) and not (
                len(wanted) >= 3 and wanted in digits(customer.phone)):
            continue
        result.append(row)
    return result


def kpis(rows):
    bought = [row for row in rows if row.days is not None]
    return {'active': sum(row.days < ACTIVE_DAYS for row in bought), 'total': len(rows),
            'gone': sum(row.days >= ACTIVE_DAYS for row in bought)}


def segment_chips(rows, segments):
    chips = [('Todos', '', len(rows))]
    chips += [(segment.name, str(segment.pk),
               sum(row.customer.segment_id == segment.pk for row in rows)) for segment in segments]
    chips.append(('Sin segmento', 'sin', sum(row.customer.segment_id is None for row in rows)))
    return chips


def gone_rows(rows, days, now):
    """Quienes llevan `days` días o más sin comprar y no recibieron WhatsApp en la última semana."""
    if not rows:
        return []
    snoozed = set(Interaction.objects.filter(
        organization_id=rows[0].customer.organization_id, type='whatsapp',
        created_at__gte=now - timedelta(days=SNOOZE_DAYS),
    ).values_list('customer_id', flat=True))
    gone = [row for row in rows
            if row.days is not None and row.days >= days and row.customer.pk not in snoozed]
    return sorted(gone, key=lambda row: -row.days)


def gone_count(rows, now):
    return len(gone_rows(rows, ACTIVE_DAYS, now))


def segment_rows(rows, segments):
    """Clientes y comprado en 90 días por segmento, y al final los que no tienen."""
    data = [{'segment': segment,
             'customers': sum(row.customer.segment_id == segment.pk for row in rows),
             'spent': sum((row.spent for row in rows if row.customer.segment_id == segment.pk), Decimal('0'))}
            for segment in segments]
    loose = [row for row in rows if row.customer.segment_id is None]
    data.append({'segment': None, 'customers': len(loose),
                 'spent': sum((row.spent for row in loose), Decimal('0'))})
    return data


# ---------------------------------------------------------------------------
# Ficha
# ---------------------------------------------------------------------------
def favorites(scope, customers):
    """{id del cliente: [los 2 productos que más compra]}, en una sola consulta."""
    if not scope.show_amounts or not customers:
        return {}
    sales = Sale.objects.for_org(scope.organization).filter(
        status='paid', customer__in=[customer.pk for customer in customers])
    if scope.branch is not None:
        sales = sales.filter(branch=scope.branch)
    items = (SaleItem.objects.filter(organization=scope.organization, sale__in=sales)
             .values('sale__customer_id', 'product__name')
             .annotate(times=Count('sale', distinct=True))
             .order_by('sale__customer_id', '-times', 'product__name'))
    result = {}
    for item in items:
        names = result.setdefault(item['sale__customer_id'], [])
        if len(names) < 2:
            names.append(item['product__name'])
    return result


def ficha(scope, customer):
    """Últimas 5 compras, lo que más compra y el ticket promedio (solo de la sucursal que se mira)."""
    empty = {'recent': [], 'top': [], 'orders': 0, 'average': None}
    if not scope.show_amounts:
        return empty
    sales = Sale.objects.for_org(scope.organization).filter(customer=customer, status='paid')
    if scope.branch is not None:
        sales = sales.filter(branch=scope.branch)
    totals = sales.aggregate(total=Sum('total'), orders=Count('id'))
    orders = totals['orders']
    items = (SaleItem.objects.filter(organization=scope.organization, sale__in=sales)
             .values('product__name', 'product__base_unit')
             .annotate(times=Count('sale', distinct=True), quantity=Sum('base_quantity'))
             .order_by('-times', '-quantity', 'product__name')[:3])
    return {
        'recent': list(sales.select_related('branch').order_by('-created_at')[:5]),
        'top': [(item['product__name'], f"{format_quantity(item['quantity'])} {item['product__base_unit']}")
                for item in items],
        'orders': orders,
        'average': (totals['total'] / orders).quantize(Decimal('0.01')) if orders else None,
    }


# ---------------------------------------------------------------------------
# La caja
# ---------------------------------------------------------------------------
def pos_matches(organization, q, limit=POS_LIMIT):
    """Hasta `limit` clientes para elegir al cobrar: nombre, celular, segmento y última compra.

    Sin montos: la caja la usa también quien no puede ver el dinero de los clientes.
    """
    text = (q or '').strip()
    if len(text) < POS_MIN_CHARS:
        return []
    needle, wanted = fold(text), digits(text)
    found = [item for item in Customer.objects.for_org(organization).values('id', 'name', 'phone', 'segment__name')
             if needle in fold(item['name']) or (len(wanted) >= 3 and wanted in digits(item['phone']))]
    found.sort(key=lambda item: (not fold(item['name']).startswith(needle), fold(item['name'])))
    found = found[:limit]

    last = {item['customer_id']: item['last'] for item in
            _paid(organization).filter(customer_id__in=[item['id'] for item in found])
            .values('customer_id').annotate(last=Max('created_at')).order_by()}
    today = timezone.localdate()
    return [{
        'id': item['id'], 'name': item['name'], 'phone': item['phone'],
        'segment': item['segment__name'] or '',
        'last': ago_text(max(0, (today - timezone.localtime(last[item['id']]).date()).days)
                         if item['id'] in last else None),
    } for item in found]
