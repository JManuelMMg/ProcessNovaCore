"""La consola de soporte: su menú y las cifras de la plataforma entera (todos los negocios)."""
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncDate
from django.urls import reverse
from django.utils import timezone

from apps.sales.models import Sale
from apps.users import deletion
from apps.users.models import Organization, User
from core import admin_stats

ZERO = Decimal('0')

MENU = (
    ('Negocios y personas', (
        ('Negocios', 'users_organization', 'storefront'),
        ('Sucursales', 'users_branch', 'location_on'),
        ('Usuarios', 'users_user', 'person'),
        ('Accesos por negocio', 'users_membership', 'badge'),
        ('Suscripciones', 'billing_subscription', 'payments'),
    )),
    ('Productos', (
        ('Productos', 'inventory_product', 'inventory_2'),
        ('Existencias', 'inventory_stock', 'stacks'),
        ('Proveedores', 'inventory_supplier', 'local_shipping'),
        ('Compras', 'inventory_purchaseorder', 'shopping_bag'),
    )),
    ('Ventas y clientes', (
        ('Ventas', 'sales_sale', 'receipt_long'),
        ('Devoluciones', 'sales_refund', 'undo'),
        ('Clientes', 'crm_customer', 'groups'),
    )),
    ('Dinero', (
        ('Facturas', 'finance_invoice', 'description'),
        ('Ingresos', 'finance_income', 'trending_up'),
        ('Gastos', 'finance_expense', 'trending_down'),
        ('Pagos de planes', 'billing_planpayment', 'payments'),
    )),
    ('Operación', (
        ('Envíos', 'logistics_shipment', 'package_2'),
        ('Empleados', 'hr_employee', 'id_card'),
    )),
    ('Control', (
        ('Cuentas eliminadas', 'users_accountdeletion', 'person_remove'),
        ('Cambios registrados', 'auditlog_logentry', 'history'),
    )),
)


def navigation(request):
    home = {'title': 'Inicio', 'icon': 'home', 'link': reverse('admin:index')}
    create = {'title': 'Crear negocio', 'icon': 'add_circle', 'link': reverse('admin:users_organization_add'),
              'permission': lambda request: request.user.has_perm('users.add_organization')}
    groups = [{'items': [create, home]}]
    for title, items in MENU:
        groups.append({'title': title, 'items': [
            {
                'title': label,
                'icon': icon,
                'link': reverse(f'admin:{name}_changelist'),
                'permission': lambda request, name=name: request.user.has_perm(
                    name.replace('_', '.view_', 1)),
            }
            for label, name, icon in items
        ]})
    return groups


def dashboard(request, context):
    """Las cifras juntan todos los negocios: solo las ve un superusuario."""
    if not request.user.is_superuser:
        return context

    today = timezone.localdate()
    paid = Sale.objects.filter(status='paid')
    by_day = dict(
        paid.filter(created_at__date__gt=today - timedelta(days=14))
        .annotate(day=TruncDate('created_at')).values('day').order_by('day')
        .annotate(total=Sum('total')).values_list('day', 'total')
    )
    days = [{'date': today - timedelta(days=n), 'total': by_day.get(today - timedelta(days=n), ZERO)}
            for n in range(13, -1, -1)]
    top = max(day['total'] for day in days)
    for index, day in enumerate(days):
        height = int(round(day['total'] / top * 100)) if top else 0
        # Texto y no número: en SVG el separador decimal siempre es el punto.
        day.update(x=f'{index * 100 / 14 + 1:.2f}', y=100 - height, h=height)

    month = Q(sale_set__status='paid', sale_set__created_at__date__gte=today.replace(day=1))
    businesses = Organization.objects.filter(is_active=True)
    recent = paid.filter(created_at__date__gt=today - timedelta(days=7)).values('organization')
    context['support'] = {
        'today': today,
        'sales_today': days[-1]['total'],
        'sales_month': paid.filter(created_at__date__gte=today.replace(day=1))
                           .aggregate(total=Sum('total'))['total'] or ZERO,
        'organizations': businesses.count(),
        'users': User.objects.filter(is_active=True).count(),
        'days': days,
        'leaving': deletion.analytics(),
        'quiet': businesses.exclude(pk__in=recent).order_by('name')[:5],
        'top': businesses.annotate(total=Sum('sale_set__total', filter=month), count=Count('sale_set', filter=month))
                         .filter(count__gt=0).order_by('-total')[:5],
    }
    context['support'].update(admin_stats.panel())
    return context
