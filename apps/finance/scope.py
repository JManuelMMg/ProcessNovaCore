"""Qué ingresos y gastos ve cada quien, y lo anulado fuera de las cuentas."""
from dataclasses import dataclass
from datetime import date, timedelta
from urllib.parse import urlencode

from django.db.models import Q
from django.utils import timezone

from apps.users.models import Branch
from core.permissions import ROLE_ADMIN, get_user_role

from .models import Income

# Lo que vino de la caja: ventas y sus cancelaciones.
FROM_SALES = Q(sale__isnull=False) | Q(type='sale')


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


def editable(model, period):
    """Los que se pueden corregir o anular desde Finanzas.

    Los de la caja se cancelan en Ventas y los de una compra, en Compras.
    """
    queryset = model.objects.for_org(period.organization)
    if period.restricted:
        queryset = queryset.filter(branch=period.branch)
    if model is Income:
        return queryset.exclude(FROM_SALES)
    return queryset.filter(purchase__isnull=True)


def month_after(month):
    return (month + timedelta(days=32)).replace(day=1)


@dataclass
class Period:
    """El mes y la sucursal que se están mirando (?mes=AAAA-MM&sucursal=N)."""

    organization: object
    month: date
    branch: object  # None: todas (administrador) o sin sucursal
    restricted: bool
    branches: list
    today: date

    @classmethod
    def from_request(cls, request):
        organization = request.organization
        today = timezone.localdate()
        current = today.replace(day=1)
        try:
            month = date.fromisoformat(f'{request.GET.get("mes", "")}-01')
        except ValueError:
            month = current
        if not 2000 <= month.year or month > current:
            month = current
        restricted, branch = visible_branch(request.user, organization)
        branches = []
        if not restricted:
            branches = list(Branch.objects.for_org(organization).filter(is_active=True)
                            .order_by('-is_main', 'name'))
            wanted = request.GET.get('sucursal')
            branch = next((item for item in branches if str(item.pk) == wanted), None)
        return cls(organization, month, branch, restricted, branches, today)

    @property
    def one_branch(self):
        return self.restricted or self.branch is not None

    @property
    def prev(self):
        return (self.month - timedelta(days=1)).replace(day=1)

    @property
    def next(self):
        following = month_after(self.month)
        return following if following <= self.today else None

    def movements(self, model):
        """Los del mes y la sucursal, anulados incluidos."""
        queryset = model.objects.for_org(self.organization).filter(
            date__gte=self.month, date__lt=month_after(self.month))
        return queryset.filter(branch=self.branch) if self.one_branch else queryset

    def query(self, month=None):
        params = {'mes': f'{month or self.month:%Y-%m}'}
        if not self.restricted and self.branch:
            params['sucursal'] = self.branch.pk
        return urlencode(params)

    @property
    def prev_query(self):
        return self.query(self.prev)

    @property
    def next_query(self):
        return self.query(self.next)
