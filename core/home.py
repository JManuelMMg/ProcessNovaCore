"""Los números del Inicio: comparaciones, gráfica de la semana, pendientes y la cuenta del mes.

`sales` llega ya filtrado por empresa, sucursal y ventas pagadas: aquí no se decide quién ve qué
venta, solo se cuenta.
"""
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from apps.finance.models import Expense, Income, Invoice
from apps.finance.scope import Period, active, limit
from apps.inventory.models import PurchaseOrder
from apps.users.models import Membership
from core.permissions import has_permission

ZERO = Decimal('0')
CENT = Decimal('0.01')


def week_numbers(sales, today):
    """Hoy contra el mismo día de la semana pasada, el ticket promedio y los 7 días de la gráfica."""
    rows = (sales.filter(created_at__date__gt=today - timedelta(days=14))
            .annotate(day=TruncDate('created_at'))
            .values('day').order_by('day')
            .annotate(total=Sum('total'), count=Count('pk')))
    by_day = {row['day']: (row['total'] or ZERO, row['count']) for row in rows}

    def of(days_ago):
        return by_day.get(today - timedelta(days=days_ago), (ZERO, 0))

    def average(first):
        days = [of(n) for n in range(first, first + 7)]
        count = sum(c for _, c in days)
        return (sum(t for t, _ in days) / count).quantize(CENT) if count else None

    total, count = of(0)
    total_before, count_before = of(7)
    now, before = average(0), average(7)

    days = [{'date': today - timedelta(days=n), 'now': of(n)[0], 'before': of(n + 7)[0]}
            for n in range(6, -1, -1)]
    top = max((day['now'] for day in days), default=ZERO)
    for index, day in enumerate(days):
        # La barra más alta llega a 84: arriba queda sitio para la etiqueta.
        height = max(0, int(round(day['now'] / top * 84))) if top else 0
        day['h'], day['y'] = height, 100 - height
        # Texto y no número: en SVG el separador decimal siempre es el punto.
        day['x'] = f'{index * 100 / 7 + 2:.2f}'
        day['mid'] = f'{(index + 0.5) * 100 / 7:.2f}'
        day['pct'] = (int(round((day['now'] - day['before']) / day['before'] * 100))
                      if day['before'] > 0 else None)

    return {
        'today': today,
        'today_vs': {
            'revenue': total,
            'count': count,
            'revenue_pct': int(round((total - total_before) / total_before * 100)) if total_before > 0 else None,
            'count_diff': count - count_before,
        },
        'ticket': {'now': now, 'diff': now - before if now is not None and before is not None else None},
        'chart': days if any(day['now'] or day['before'] for day in days) else [],
    }


def pending(request):
    """Lo que hay que atender además del inventario. Cada cifra, solo si el rol puede verla."""
    user, organization = request.user, request.organization
    found = {}
    if has_permission(user, 'purchases'):
        orders = limit(active(PurchaseOrder.objects.for_org(organization)), user, organization)
        found['orders_waiting'] = orders.filter(status='sent').count()
        found['purchases_unpaid'] = orders.filter(status='received', paid_on__isnull=True).count()
    if has_permission(user, 'finance'):
        # Igual que la lista de facturas a la que lleva: de toda la empresa.
        found['invoices_unstamped'] = (Invoice.objects.for_org(organization)
                                       .filter(cfdi_status='pending')
                                       .exclude(status='cancelled').count())
    return found


def month_money(request):
    """Entró, salió y quedó este mes, con las mismas reglas que la pantalla de Finanzas."""
    if not has_permission(request.user, 'finance'):
        return None
    period = Period.from_request(request)
    entered, spent = (
        active(period.movements(model)).aggregate(total=Sum('amount'))['total'] or ZERO
        for model in (Income, Expense)
    )
    return {'entered': entered, 'spent': spent, 'left': entered - spent}


SEGMENTS = 13


def goal(organization, sold):
    """Cuánto va de la meta del mes; las rayas del medidor, de izquierda a derecha."""
    target = organization.monthly_sales_goal
    pct = int(sold / target * 100) if target else 0
    filled = round(min(pct, 100) * SEGMENTS / 100)
    return {
        'target': target,
        'sold': sold,
        'pct': pct,
        'segments': [(-90 + n * 180 // (SEGMENTS - 1), n < filled) for n in range(SEGMENTS)],
    }


def team(request):
    """Las caras de arriba: solo para quien administra usuarios."""
    if not has_permission(request.user, 'users_manage'):
        return {}
    members = (Membership.objects.filter(organization=request.organization, is_active=True)
               .select_related('user').order_by('joined_at', 'pk'))
    faces = [(m.user.get_full_name() or m.user.username) for m in members[:3]]
    return {'team_faces': faces, 'team_more': max(0, members.count() - 3)}


def latest_and_branches(request, sales):
    """Las últimas ventas y, para quien ve toda la empresa, cuánto lleva cada sucursal en el mes."""
    everything = sales.model.objects.for_org(request.organization)
    if request.user_role != 'admin_central' and request.branch:
        everything = everything.filter(branch=request.branch)
    found = {'latest_sales': [], 'by_branch': []}
    if has_permission(request.user, 'sales_history'):
        found['latest_sales'] = list(everything.select_related('customer', 'branch')
                                     .prefetch_related('items__product').order_by('-created_at')[:6])
    if request.user_role == 'admin_central':
        month = timezone.localdate().replace(day=1)
        rows = list(sales.filter(created_at__date__gte=month, branch__isnull=False)
                    .values('branch__name').annotate(total=Sum('total')).order_by('-total'))
        everything_sold = sum((row['total'] for row in rows), ZERO)
        found['by_branch'] = [{'name': row['branch__name'], 'total': row['total'],
                               'pct': int(round(row['total'] / everything_sold * 100)) if everything_sold else 0}
                              for row in rows[:4]]
    return found
