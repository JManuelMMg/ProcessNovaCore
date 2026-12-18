"""Qué ingresos y gastos ve cada quien, y lo anulado fuera de las cuentas."""
from apps.users.models import Branch
from core.permissions import ROLE_ADMIN, get_user_role


def active(queryset):
    return queryset.filter(cancelled_at__isnull=True)


def visible_branch(user, organization):
    """(solo_una, sucursal): el administrador ve todas; los demás, la suya o la principal."""
    if get_user_role(user) == ROLE_ADMIN:
        return False, None
    membership = getattr(user, 'membership', None)
    branch = membership.branch if membership else None
    if branch is None:
        branch = (Branch.objects.for_org(organization).filter(is_active=True)
                  .order_by('-is_main', 'id').first())
    return True, branch


def limit(queryset, user, organization):
    restricted, branch = visible_branch(user, organization)
    return queryset.filter(branch=branch) if restricted else queryset
