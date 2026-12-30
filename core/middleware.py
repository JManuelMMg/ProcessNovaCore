import logging

from django.conf import settings
from django.core.cache import cache

from apps.users.deletion import purge_due
from apps.users.models import Membership, Branch

logger = logging.getLogger(__name__)


class VersionWithoutSessionMiddleware:
    """/version.json no usa la sesión: aunque llegue la cookie, no la renueva. Va antes de SessionMiddleware."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path_info == '/version.json':
            request.COOKIES.pop(settings.SESSION_COOKIE_NAME, None)
        return self.get_response(request)


class PurgeDeletedAccountsMiddleware:
    """Sin tarea programada en Render: las bajas vencidas se borran con las visitas, cada hora."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path_info != '/version.json' and not request.path_info.startswith('/.well-known/') \
                and cache.add('purge-deleted-accounts', 1, 3600):
            try:
                purge_due()
            except Exception:
                logger.exception('No se pudieron revisar las bajas pendientes')
        return response


class TenantMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.organization = None
        request.membership = None
        request.user_role = 'employee'
        request.branch = None

        if request.user.is_authenticated:
            # Sin caché: desactivar o cambiar de rol debe aplicar de inmediato.
            membership = Membership.objects.select_related('organization', 'branch').filter(
                user=request.user, is_active=True,
            ).first()
            if membership:
                self._attach(request, membership)

        return self.get_response(request)

    def _attach(self, request, membership):
        request.membership = membership
        request.organization = membership.organization
        request.user_role = membership.role

        branch_id = request.session.get('active_branch_id')
        if branch_id:
            request.branch = Branch.objects.filter(
                id=branch_id,
                organization=membership.organization,
                is_active=True,
            ).first()

        if not request.branch:
            request.branch = membership.branch

        if not request.branch:
            request.branch = Branch.objects.filter(
                organization=membership.organization,
                is_active=True,
            ).order_by('-is_main', 'id').first()
