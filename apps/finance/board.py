"""Tablero de Finanzas: los hechos que el servidor entrega a las tarjetas, gráficas y detalle."""
from collections import defaultdict
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Q, Sum
from django.db.models.functions import TruncDate

from apps.sales.models import Sale, SalesPayment
from apps.users.models import Branch

from .models import Expense, Income
from .scope import active, month_after

WINDOW_MONTHS = 6
DETAIL_LIMIT = 2000


def window_start(month):
    """Primer día del mes más antiguo de la ventana, que termina en `month` (inclusive)."""
    first = month
    for _ in range(WINDOW_MONTHS - 1):
        first = (first - timedelta(days=1)).replace(day=1)
    return first


def cents(amount):
    return int((amount * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def facts(period):
    """Lo que entró, salió y se vendió en la ventana, en centavos y agrupado.

    Cada fila: {'d': día, 'k': tipo, 'c': código, 'b': sucursal o None, 'a': centavos, 'm': formas de pago}.
    Tipos: 'i' ingreso (c = tipo), 'e' gasto (c = categoría), 'v' ventas pagadas (a = cuántas),
    'p' pago de una venta (c = forma de pago). 'm' solo va en 'i' de una venta y en 'v'.
    """
    first, until = window_start(period.month), month_after(period.month)

    def scoped(queryset):
        return queryset.filter(branch=period.branch) if period.one_branch else queryset

    organization = period.organization
    incomes = scoped(active(Income.objects.for_org(organization).filter(date__gte=first, date__lt=until)))
    expenses = scoped(active(Expense.objects.for_org(organization).filter(date__gte=first, date__lt=until)))
    sales = scoped(Sale.objects.for_org(organization).filter(
        status='paid', created_at__date__gte=first, created_at__date__lt=until))

    # Las formas de pago de cada venta: las de las ventas contadas y las de las que dieron un ingreso.
    income_sales = incomes.filter(sale__isnull=False).order_by().values('sale_id')
    payments = (SalesPayment.objects.for_org(organization)
                .filter(Q(sale__in=sales.order_by().values('pk')) | Q(sale__in=income_sales))
                .order_by().values('sale_id', 'method').annotate(total=Sum('amount')))
    by_sale = defaultdict(dict)
    for payment in payments:
        by_sale[payment['sale_id']][payment['method']] = payment['total']

    grouped = defaultdict(int)

    def add(day, kind, code, branch_id, amount, methods=()):
        grouped[(day.isoformat(), kind, code, branch_id, tuple(methods))] += amount

    for row in (expenses.order_by().values('date', 'category', 'branch_id')
                .annotate(total=Sum('amount'))):
        add(row['date'], 'e', row['category'], row['branch_id'], cents(row['total']))

    for row in (incomes.filter(sale__isnull=True).order_by().values('date', 'type', 'branch_id')
                .annotate(total=Sum('amount'))):
        add(row['date'], 'i', row['type'], row['branch_id'], cents(row['total']))

    for row in (incomes.filter(sale__isnull=False).order_by()
                .values('date', 'type', 'branch_id', 'sale_id').annotate(total=Sum('amount'))):
        add(row['date'], 'i', row['type'], row['branch_id'], cents(row['total']),
            sorted(by_sale.get(row['sale_id'], {})))

    for sale in (sales.order_by().annotate(day=TruncDate('created_at'))
                 .values('pk', 'branch_id', 'change_amount', 'day')):
        collected = by_sale.get(sale['pk'], {})
        add(sale['day'], 'v', '', sale['branch_id'], 1, sorted(collected))
        for method, amount in collected.items():
            if method == 'cash':
                # El cajero guarda lo que dio el cliente; el cambio se devolvió del efectivo.
                amount = max(amount - sale['change_amount'], Decimal('0'))
            add(sale['day'], 'p', method, sale['branch_id'], cents(amount))

    def order(item):
        (day, kind, code, branch_id, methods), _ = item
        return day, kind, code, -1 if branch_id is None else branch_id, methods

    return [
        {'d': day, 'k': kind, 'c': code, 'b': branch_id, 'a': amount, 'm': list(methods)}
        for (day, kind, code, branch_id, methods), amount in sorted(grouped.items(), key=order)
    ]


def labels(period):
    """Los nombres que se muestran: código a texto, y las sucursales que esta persona puede ver."""
    branches = Branch.objects.for_org(period.organization)
    if period.restricted:
        branches = branches.filter(pk=period.branch.pk) if period.branch else branches.none()
    names = {str(branch.pk): branch.name for branch in branches}
    names['null'] = 'Sin sucursal'
    return {
        'categories': {code: str(name) for code, name in Expense.CATEGORY_CHOICES},
        'income_types': {code: str(name) for code, name in Income.INCOME_TYPE_CHOICES},
        'methods': {code: str(name) for code, name in SalesPayment.PAYMENT_METHODS},
        'branches': names,
    }
