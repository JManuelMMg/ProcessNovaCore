"""Tablero de Finanzas: los hechos que el servidor entrega a las tarjetas, gráficas y detalle."""
import calendar
from collections import defaultdict
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncDate
from django.urls import reverse
from django.utils import timezone

from apps.sales.models import Sale, SalesPayment
from apps.users.models import Branch

from .models import Expense, Income
from .scope import FROM_SALES, active, editable, month_after
from .templatetags.money import cents as pesos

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


def _payments_by_sale(organization, sale_ids):
    """{venta: {forma de pago: lo pagado}} de las ventas que dan estas subconsultas de ids."""
    condition = Q()
    for ids in sale_ids:
        condition |= Q(sale__in=ids)
    payments = (SalesPayment.objects.for_org(organization).filter(condition)
                .order_by().values('sale_id', 'method').annotate(total=Sum('amount')))
    by_sale = defaultdict(dict)
    for payment in payments:
        by_sale[payment['sale_id']][payment['method']] = payment['total']
    return by_sale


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
    by_sale = _payments_by_sale(organization, [
        sales.order_by().values('pk'),
        incomes.filter(sale__isnull=False).order_by().values('sale_id'),
    ])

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


def _shift(month, by):
    """El mes 'AAAA-MM' que queda `by` meses antes (negativo) o después."""
    year, number = divmod(int(month[:4]) * 12 + int(month[5:7]) - 1 + by, 12)
    return f'{year:04d}-{number + 1:02d}'


def _wanted(row, branch, category, method):
    """Si el hecho cuenta con estos filtros: una categoría deja solo gastos; una forma de pago, solo ventas."""
    if branch is not None and row['b'] != branch:
        return False
    kind = row['k']
    if category:
        return kind == 'e' and row['c'] == category
    if method:
        if kind == 'e':
            return False
        if kind == 'p':
            return row['c'] == method
        return method in row['m']
    return True


def summarize(facts, month, filters=None, today=None):
    """Tarjetas y gráficas del mes a partir de los hechos. Se repite igual en finance-board-core.js."""
    filters = filters or {}
    branch, category, method = filters.get('branch'), filters.get('category'), filters.get('method')
    today = today or timezone.localdate().isoformat()
    current = today[:7] == month
    # El mes en curso se compara con los mismos días del anterior; uno ya pasado, con el anterior completo.
    through = int(today[8:10]) if current else 31
    before = _shift(month, -1)

    totals = {key: {'cur': 0, 'prev': 0} for key in ('entered', 'spent', 'sales')}
    by_day, by_month = {}, {_shift(month, n): [0, 0] for n in range(1 - WINDOW_MONTHS, 1)}
    by_category, by_method, by_branch = defaultdict(int), defaultdict(int), {}
    empty = True

    for row in facts:
        if not _wanted(row, branch, category, method):
            continue
        day, kind, amount = row['d'], row['k'], row['a']
        row_month = day[:7]
        if kind in ('i', 'e') and row_month in by_month:
            by_month[row_month][0 if kind == 'i' else 1] += amount
        total = {'i': 'entered', 'e': 'spent', 'v': 'sales'}.get(kind)
        if row_month == month:
            if total:
                empty = False
                totals[total]['cur'] += amount
            if kind in ('i', 'e'):
                side = 0 if kind == 'i' else 1
                by_day.setdefault(day, [0, 0])[side] += amount
                by_branch.setdefault(row['b'], [0, 0])[side] += amount
            if kind == 'e':
                by_category[row['c']] += amount
            if kind == 'p':
                by_method[row['c']] += amount
        elif total and row_month == before and int(day[8:10]) <= through:
            totals[total]['prev'] += amount

    def card(values, hidden):
        return {'cur': None, 'prev': None} if hidden else dict(values)

    entered, spent = totals['entered'], totals['spent']
    left_hidden = bool(category or method)
    cards = {
        'entered': card(entered, bool(category)),
        'spent': card(spent, bool(method)),
        'left': card({'cur': entered['cur'] - spent['cur'], 'prev': entered['prev'] - spent['prev']},
                     left_hidden),
        'sales': card(totals['sales'], bool(category)),
    }

    year, number = int(month[:4]), int(month[5:7])
    days = calendar.monthrange(year, number)[1]
    if current:
        days = min(days, through)
    daily = []
    for number_of_day in range(1, days + 1):
        key = f'{month}-{number_of_day:02d}'
        came, went = by_day.get(key, (0, 0))
        daily.append({'d': key, 'entered': came, 'spent': went})

    def ranked(amounts):
        return [{'c': code, 'total': total}
                for code, total in sorted(amounts.items(), key=lambda item: (-item[1], item[0]))]

    return {
        'cards': cards,
        'daily': daily,
        'categories': ranked(by_category),
        'methods': ranked(by_method),
        'months': [{'m': key, 'entered': came, 'spent': went} for key, (came, went) in by_month.items()],
        'branches': [{'b': key, 'entered': came, 'spent': went}
                     for key, (came, went) in sorted(by_branch.items(), key=lambda item: (item[0] is None, item[0] or 0))],
        'empty': empty,
    }


def detail_rows(period):
    """Lo del mes en renglones: las ventas de la caja juntas por día, sucursal y formas de pago; lo demás, uno por uno."""
    limit = DETAIL_LIMIT
    organization = period.organization
    names = {branch.pk: branch.name for branch in Branch.objects.for_org(organization)}

    def row(day, kind, cat, branch_id, concept, cents_, **extra):
        return {'date': day, 'kind': kind, 'cat': cat, 'branch_id': branch_id,
                'branch': names.get(branch_id, 'Sin sucursal'), 'methods': [], 'concept': concept,
                'note': '', 'cents': cents_, 'edit_url': None, 'sales_url': None, 'count': 1, **extra}

    incomes = active(period.movements(Income))
    box = incomes.filter(FROM_SALES)
    by_sale = _payments_by_sale(organization, [box.filter(sale__isnull=False).order_by().values('sale_id')])
    groups = {}
    for entry in (box.order_by().values('date', 'branch_id', 'type', 'sale_id')
                  .annotate(total=Sum('amount'), sales=Count('pk'))):
        methods = tuple(sorted(by_sale.get(entry['sale_id'], {})))
        group = groups.setdefault((entry['date'], entry['branch_id'], methods), {'cents': 0, 'count': 0})
        group['cents'] += cents(entry['total'])
        if entry['type'] == 'sale':
            group['count'] += entry['sales']

    rows = []
    for (day, branch_id, methods), group in sorted(
            groups.items(), key=lambda item: (item[0][0], -1 if item[0][1] is None else item[0][1], item[0][2])):
        sales_url = f"{reverse('sales:sale_list')}?from={day.isoformat()}&to={day.isoformat()}"
        rows.append(row(day, 'i', 'sale', branch_id, 'Ventas de la caja', group['cents'],
                        methods=list(methods), sales_url=sales_url, count=group['count']))

    def manual(model, movements, kind, code, display, url_name):
        # Basta con traer `limit + 1` de cada tipo: si hay más, ya se sabe que hay renglones de sobra.
        found = list(movements.order_by('-date', '-pk')[:limit + 1])
        can_edit = set(editable(model, period).filter(pk__in=[item.pk for item in found])
                       .values_list('pk', flat=True))
        for item in found:
            rows.append(row(
                item.date, kind, getattr(item, code), item.branch_id, getattr(item, display)(),
                cents(item.amount), note=item.description,
                edit_url=reverse(url_name, args=[item.pk]) if item.pk in can_edit else None))

    manual(Income, incomes.exclude(FROM_SALES), 'i', 'type', 'get_type_display', 'finance:income_edit')
    manual(Expense, active(period.movements(Expense)), 'e', 'category', 'get_category_display',
           'finance:expense_edit')

    rows.sort(key=lambda item: item['date'], reverse=True)
    return {'rows': rows[:limit], 'capped': len(rows) > limit}


def board(period):
    """Todo lo que la pantalla necesita: hechos, nombres, resumen sin filtros y detalle."""
    data = facts(period)
    month, today = f'{period.month:%Y-%m}', period.today.isoformat()
    return {
        'facts': data,
        'labels': labels(period),
        'month': month,
        'today': today,
        'restricted': period.restricted,
        'summary': summarize(data, month, None, today),
        'detail': detail_rows(period),
    }


MONTHS_ES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic']
CARD_LABELS = {'entered': 'Entró', 'spent': 'Salió', 'left': 'Quedó', 'sales': 'Ventas'}


def percent_change(cur, prev):
    """Cuánto cambió contra el período anterior, en %. None si no hay con qué comparar."""
    if cur is None or prev is None or prev == 0:
        return None
    return (cur - prev) * 100 / abs(prev)


def card_view(key, cur, prev):
    """Una tarjeta como se ve: título, cifra, cambio y su tono. Se repite igual en finance-board-core.js."""
    view = {'key': key, 'label': CARD_LABELS[key], 'value': '—', 'delta': '', 'tone': 'flat', 'negative': False}
    if cur is None:
        return view
    view['value'] = str(cur) if key == 'sales' else pesos(cur)
    view['negative'] = key == 'left' and cur < 0
    change = percent_change(cur, prev)
    if change is None:
        view['delta'] = '—'
        return view
    shown = int(abs(change) + 0.5)
    if shown == 0:
        view['delta'] = 'Sin cambio contra el mes anterior'
        return view
    up = change > 0
    view['delta'] = f"{'▲' if up else '▼'} {shown} % contra el mes anterior"
    # Gastar más es malo; en lo demás, subir es bueno.
    view['tone'] = 'good' if up != (key == 'spent') else 'bad'
    return view


def card_rows(cards):
    return [card_view(key, cards[key]['cur'], cards[key]['prev']) for key in ('entered', 'spent', 'left', 'sales')]


def tables(summary, names):
    """Lo mismo que dibujan las gráficas, como tablas de texto (sin JavaScript y para lector de pantalla)."""
    def named(group, code):
        return names[group].get(code, code)

    return {
        'daily': [{'day': int(row['d'][8:10]), 'entered': row['entered'], 'spent': row['spent']}
                  for row in summary['daily']],
        'categories': [{'label': named('categories', row['c']), 'total': row['total']}
                       for row in summary['categories']],
        'methods': [{'label': named('methods', row['c']), 'total': row['total']} for row in summary['methods']],
        'months': [{'label': f"{MONTHS_ES[int(row['m'][5:7]) - 1]} {row['m'][:4]}",
                    'entered': row['entered'], 'spent': row['spent']} for row in summary['months']],
        'branches': [{'label': names['branches'].get('null' if row['b'] is None else str(row['b']), 'Sin sucursal'),
                      'entered': row['entered'], 'spent': row['spent'], 'left': row['entered'] - row['spent']}
                     for row in summary['branches']],
    }
