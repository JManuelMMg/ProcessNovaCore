"""Hace cumplir el plan: las funciones que no trae y la cuenta en solo lectura."""
from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import redirect

from core.permissions import has_permission

from . import plans, services
from .models import READONLY

# Todo lo que cuelga de estos espacios de nombres necesita la función.
NAMESPACE_FEATURES = {
    'purchases': 'purchases', 'crm': 'customers', 'finance': 'finance',
    'ai_engine': 'ai', 'logistics': 'logistics', 'hr': 'hr',
}
# La caja busca clientes, fía y cobra lo fiado en todos los planes.
OPEN_VIEWS = {'crm:api_customer_search', 'crm:debt_list', 'crm:customer_payment'}
# Escrituras que siguen permitidas en solo lectura. La venta sin conexión se revisa en su vista.
READONLY_ALLOWED = {
    'login', 'logout', 'register', 'password_change', 'password_reset', 'password_reset_confirm',
    'username_recovery', 'users:branch_switch', 'sales:api_switch_branch', 'sales:api_sync_offline',
    # Una cuenta vencida tiene que poder pagar y cancelar.
    'billing:pay', 'billing:check', 'billing:free', 'users:subscription',
    # Alargar la sesión de la app instalada no registra ningún cambio del negocio.
    'app_session',
}
SAFE_METHODS = ('GET', 'HEAD', 'OPTIONS')


class PlanMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Se consulta antes de la vista para que el aviso de pago salga en todas las pantallas.
        request.subscription = services.subscription_of(getattr(request, 'organization', None))
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        subscription = request.subscription
        match = request.resolver_match
        if not subscription or request.user.is_superuser or match.namespace == 'admin':
            return None

        feature = NAMESPACE_FEATURES.get(match.namespace)
        if feature and match.view_name not in OPEN_VIEWS and not subscription.has_feature(feature):
            return self._refuse(
                request, f'Tu plan {subscription.plan_info.name} no incluye {plans.FEATURES[feature]}.')

        if (request.method not in SAFE_METHODS and match.view_name not in READONLY_ALLOWED
                and subscription.status() == READONLY):
            return self._refuse(
                request, 'Tu cuenta está en solo lectura: puedes consultar y exportar, pero no registrar cambios.')
        return None

    def _refuse(self, request, message):
        if '/api/' in request.path:
            return JsonResponse({'success': False, 'error': message}, status=403)
        messages.error(request, message)
        return redirect('billing:plan' if has_permission(request.user, 'users_manage') else 'dashboard')
