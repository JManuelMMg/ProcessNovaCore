"""Cifras del tablero de Finanzas: indicadores y series para las gráficas."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum
from django.utils.formats import date_format

from apps.sales.models import SaleItem, SalesPayment

from .models import Expense, Income
from .scope import active, month_after
from .templatetags.money import money

MONTHS = 6


def _movements(period, model, start, end):
    """Importe por día, sin anulados, de la sucursal que se mira."""
    queryset = active(model.objects.for_org(period.organization).filter(date__gte=start, date__lt=end))
    if period.one_branch:
        queryset = queryset.filter(branch=period.branch)
    return dict(queryset.order_by().values_list('date').annotate(Sum('amount')))


def _point(label, a, b):
    return {'label': label, 'a': float(a), 'b': float(b), 'ta': money(a), 'tb': money(b)}


def _bar(label, value):
    return {'label': label, 'value': float(value), 'text': money(value)}


def _delta(now, before):
    if not before:
        return None
    return f'{round((now - before) / abs(before) * 100):+d}%'


def figures(period):
    start = period.month
    for _ in range(MONTHS - 1):
        start = (start - timedelta(days=1)).replace(day=1)
    end = month_after(period.month)
    entered = _movements(period, Income, start, end)
    spent = _movements(period, Expense, start, end)

    def total(days, first, last):
        return sum((amount for day, amount in days.items() if first <= day <= last), Decimal('0'))

    by_month, month = [], start
    while month <= period.month:
        last = month_after(month) - timedelta(days=1)
        by_month.append(_point(date_format(month, 'M'), total(entered, month, last), total(spent, month, last)))
        month = month_after(month)

    # El mes en curso se compara con los mismos días del anterior; uno cerrado, completo.
    current = period.month <= period.today < end
    last_day = period.today if current else end - timedelta(days=1)
    before = period.prev
    before_end = period.month - timedelta(days=1)
    if current:
        before_end = min(before_end, before + timedelta(days=last_day.day - 1))

    running, a, b = [], Decimal('0'), Decimal('0')
    day = period.month
    while day <= last_day:
        a += entered.get(day, 0)
        b += spent.get(day, 0)
        running.append(_point(str(day.day), a, b))
        day += timedelta(days=1)

    came, went = total(entered, period.month, end), total(spent, period.month, end)
    came_before, went_before = total(entered, before, before_end), total(spent, before, before_end)

    def kpi(label, value, now, previous, more_is_good=True, text=None):
        delta = _delta(now, previous)
        return {'label': label, 'value': text or money(value), 'delta': delta, 'negative': value < 0,
                'good': None if delta is None else (now >= previous) == more_is_good}

    margin = round((came - went) / came * 100) if came else None
    kpis = [
        kpi('Entró', came, came, came_before),
        kpi('Salió', went, went, went_before, more_is_good=False),
        kpi('Quedó', came - went, came - went, came_before - went_before),
        {'label': 'Margen', 'value': '—' if margin is None else f'{margin}%', 'delta': None,
         'good': None, 'negative': bool(margin and margin < 0)},
    ]
    return {'kpis': kpis, 'by_month': by_month, 'running': running,
            'compared_with': date_format(before, 'F'), 'same_days': current, **_sales(period, end)}


def _sales(period, end):
    """Cómo se cobró y qué se vendió más en el mes."""
    filters = {'organization': period.organization, 'sale__status': 'paid',
               'sale__created_at__date__gte': period.month, 'sale__created_at__date__lt': end}
    if period.one_branch:
        filters['sale__branch'] = period.branch
    payments = SalesPayment.objects.filter(**filters)
    methods = defaultdict(Decimal, payments.order_by().values_list('method').annotate(Sum('amount')))
    # El cambio se devuelve: no es dinero que haya entrado.
    sales = payments.values_list('sale_id', 'sale__change_amount').distinct()
    methods['cash'] -= sum((change for _, change in sales), Decimal('0'))
    labels = dict(SalesPayment.PAYMENT_METHODS)
    top = (SaleItem.objects.filter(**filters).values('product__name')
           .annotate(sum=Sum('total')).order_by('-sum')[:5])
    return {
        'by_payment': [_bar(labels.get(code, code), value)
                       for code, value in sorted(methods.items(), key=lambda item: -item[1]) if value > 0],
        'top_products': [_bar(row['product__name'], row['sum']) for row in top],
    }
