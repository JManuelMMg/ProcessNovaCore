"""Las tarjetas y gráficas de la consola de soporte. Todo sale de datos guardados; nada de ejemplo.

Las coordenadas de los SVG van como texto: ahí el separador decimal siempre es el punto.
"""
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Count, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from apps.billing import plans
from apps.billing.models import PlanPayment, Subscription, add_months
from apps.inventory.models import Product
from apps.sales.models import Sale
from apps.users.models import AccountDeletion, Organization

ZERO = Decimal('0')
MONTHS = ('Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic')


def change(now, before):
    """Cambio en %, o None si antes no hubo nada con qué comparar."""
    return int(round((now - before) / before * 100)) if before else None


def line(values, height=40):
    """Puntos de una línea sobre un lienzo de 100 × `height`."""
    top = max(values, default=0) or 1
    step = 100 / max(len(values) - 1, 1)
    return ' '.join(f'{i * step:.1f},{height - 2 - float(v) / float(top) * (height - 4):.1f}'
                    for i, v in enumerate(values))


def cards(today):
    start30 = today - timedelta(days=29)
    joined = dict(Organization.objects.filter(created_at__date__gte=start30)
                  .annotate(day=TruncDate('created_at')).values_list('day').annotate(n=Count('pk')).order_by())
    buckets = [sum(joined.get(start30 + timedelta(days=i * 3 + j), 0) for j in range(3)) for i in range(10)]
    top = max(buckets) or 1

    paid = Sale.objects.filter(status='paid')
    daily = dict(paid.filter(created_at__date__gte=start30).annotate(day=TruncDate('created_at'))
                 .values_list('day').annotate(n=Count('pk')).order_by())
    counts = [daily.get(start30 + timedelta(days=i), 0) for i in range(30)]
    previous = paid.filter(created_at__date__lt=start30,
                           created_at__date__gte=start30 - timedelta(days=30)).count()

    six, twelve = add_months(today, -6), add_months(today, -12)

    def total(queryset, field, amount):
        now = queryset.filter(**{f'{field}__date__gt': six}).aggregate(t=Sum(amount))['t'] or ZERO
        before = (queryset.filter(**{f'{field}__date__gt': twelve, f'{field}__date__lte': six})
                  .aggregate(t=Sum(amount))['t'] or ZERO)
        return {'total': now, 'change': change(now, before)}

    return {
        'joined': {'total': sum(buckets), 'bars': [
            {'x': f'{i * 10 + 3.5:.1f}', 'y': f'{36 - n / top * 30:.1f}', 'h': f'{n / top * 30 + 2:.1f}'}
            for i, n in enumerate(buckets)]},
        'tickets': {'total': sum(counts), 'change': change(sum(counts), previous), 'line': line(counts)},
        'sold': total(paid, 'created_at', 'total'),
        'income': total(PlanPayment.objects.filter(status='paid'), 'paid_at', 'amount'),
    }


def growth(today):
    """Negocios registrados acumulados, mes por mes, en lo que va del año."""
    before = Organization.objects.filter(created_at__date__lt=date(today.year, 1, 1)).count()
    running, points = before, []
    for month in range(1, today.month + 1):
        running += Organization.objects.filter(created_at__year=today.year, created_at__month=month).count()
        points.append(running)
    return {'total': running, 'new': running - before, 'line': line(points if len(points) > 1 else [before, running]),
            'first': MONTHS[0], 'last': MONTHS[today.month - 1]}


def by_plan(businesses):
    """La dona: cuántos negocios activos hay en cada plan."""
    counts = dict(Subscription.objects.filter(organization__is_active=True)
                  .values_list('plan').annotate(n=Count('pk')).order_by())
    rows = [(plan.name, counts.get(plan.key, 0)) for plan in plans.PLANS.values()]
    rows.append(('Sin suscripción', businesses - sum(n for _, n in rows)))
    tones = ('#17181c', '#4b4d55', '#85878f', '#bbbdc3', '#e3e4e7')
    total, used, slices = sum(n for _, n in rows), 0.0, []
    for (name, n), tone in zip(rows, tones):
        share = n / total * 100 if total else 0
        slices.append({'name': name, 'n': n, 'tone': tone, 'dash': f'{share:.2f} {100 - share:.2f}',
                       'offset': f'{25 - used:.2f}'})
        used += share
    return {'total': total, 'slices': slices}


def month_by_business(businesses, today):
    """Venta del mes por negocio, contra su meta y contra el mes anterior."""
    first = today.replace(day=1)
    paid = Sale.objects.filter(status='paid')

    def totals(**when):
        return dict(paid.filter(**when).values_list('organization').annotate(t=Sum('total')).order_by())

    now = totals(created_at__date__gte=first)
    before = totals(created_at__date__gte=add_months(first, -1), created_at__date__lt=first)
    names = dict(businesses.values_list('pk', 'name'))
    goals = dict(businesses.exclude(monthly_sales_goal=None).values_list('pk', 'monthly_sales_goal'))
    best = max(now.values(), default=ZERO)
    everything = sum(now.values(), ZERO)
    top = []
    for pk, total in sorted(now.items(), key=lambda item: -item[1]):
        if pk in names:
            top.append({'pk': pk, 'name': names[pk], 'total': total, 'change': change(total, before.get(pk, ZERO)),
                        'share': int(round(total / everything * 100)), 'width': int(round(total / best * 100))})
        if len(top) == 4:
            break
    targets = []
    for pk, goal in sorted(goals.items(), key=lambda item: -now.get(item[0], ZERO))[:5]:
        if goal > 0:
            done = now.get(pk, ZERO)
            targets.append({'pk': pk, 'name': names[pk], 'done': done, 'goal': goal,
                            'pct': int(done / goal * 100), 'width': min(int(done / goal * 100), 100)})
    return {'top': top, 'total': everything, 'targets': targets,
            'reached': sum(1 for row in targets if row['pct'] >= 100)}


def funnel(businesses, today):
    """Cuántos negocios llegan a cada paso."""
    ids = businesses.values('pk')
    steps = [
        ('Registrados', businesses.count()),
        ('Con productos', Product.objects.filter(organization__in=ids).values('organization').distinct().count()),
        ('Con ventas', Sale.objects.filter(status='paid', organization__in=ids)
            .values('organization').distinct().count()),
        ('Pagando un plan', Subscription.objects.filter(organization__in=ids, paid_until__gte=today)
            .exclude(plan=plans.FREE).count()),
    ]
    top = steps[0][1] or 1
    rows = []
    for index, (name, n) in enumerate(steps):
        width = max(n / top * 100, 4)
        rows.append({'name': name, 'n': n, 'pct': int(round(n / top * 100)), 'y': index * 26,
                     'x': f'{(100 - width) / 2:.2f}', 'width': f'{width:.2f}'})
    return rows


def todo(businesses, today):
    """Lo que pide una acción de soporte, con su enlace."""
    recent = Sale.objects.filter(status='paid', created_at__date__gt=today - timedelta(days=7)).values('organization')
    rows = (
        ('Urgente', PlanPayment.objects.filter(status='review').count(),
         'Pagos de planes por revisar', 'billing_planpayment', '?status__exact=review'),
        ('Pronto', AccountDeletion.objects.filter(status='pending').count(),
         'Cuentas por borrar', 'users_accountdeletion', '?status__exact=pending'),
        ('Revisar', businesses.exclude(pk__in=recent).count(),
         'Negocios sin ventas en 7 días', 'users_organization', ''),
    )
    return [{'level': level, 'n': n, 'label': label, 'url': url, 'query': query}
            for level, n, label, url, query in rows if n]


def panel():
    today = timezone.localdate()
    businesses = Organization.objects.filter(is_active=True)
    return {
        'cards': cards(today),
        'growth': growth(today),
        'plans': by_plan(businesses.count()),
        'month': month_by_business(businesses, today),
        'funnel': funnel(businesses, today),
        'todo': todo(businesses, today),
    }
