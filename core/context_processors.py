from django.conf import settings
from django.core.cache import cache
from django.db.models import F
from django.utils.functional import SimpleLazyObject

from apps.finance.scope import active, limit
from apps.inventory.models import PurchaseOrder, Stock
from core.permissions import has_permission, ROLE_LABELS, get_user_role, MODULE_PERMISSIONS


def tenant_context(request):
    if not request.user.is_authenticated:
        return {}

    role = get_user_role(request.user)
    can = {module: has_permission(request.user, module) for module in MODULE_PERMISSIONS}

    return {
        'current_organization': getattr(request, 'organization', None),
        'current_branch': getattr(request, 'branch', None),
        'user_role': role,
        'user_role_label': ROLE_LABELS.get(role, role),
        'can': can,
        'menu_counts': SimpleLazyObject(lambda: _menu_counts(request, can)),
    }


def _menu_counts(request, can):
    """Los globos del menú. Con caché de un minuto: el menú sale en todas las pantallas."""
    organization = getattr(request, 'organization', None)
    if not organization:
        return {}
    everywhere = request.user_role == 'admin_central' or not request.branch
    key = f'menu_{organization.pk}_{"all" if everywhere else request.branch.pk}'
    counts = cache.get(key)
    if counts is None:
        low = Stock.objects.for_org(organization).filter(quantity__lte=F('min_quantity'))
        if not everywhere:
            low = low.filter(branch=request.branch)
        orders = limit(active(PurchaseOrder.objects.for_org(organization)), request.user, organization)
        counts = {'low': low.count(), 'orders': orders.filter(status='sent').count()}
        cache.set(key, counts, 60)
    return counts


def google_login(request):
    return {'google_enabled': bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)}


def app_version(request):
    return {'app_version': settings.APP_VERSION}
