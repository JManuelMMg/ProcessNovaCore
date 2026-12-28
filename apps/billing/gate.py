"""Frena las pantallas que el plan del negocio no incluye."""
from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import redirect, render

from . import access

# Apps del negocio. Lo demás (entrar, salir, «Mi plan», textos legales) queda abierto.
APPS = ('sales', 'purchases', 'inventory', 'crm', 'finance', 'hr', 'logistics', 'ai_engine',
        'notifications', 'users')
# Siempre abiertas: cancelar la suscripción es un derecho, y las ventas hechas sin
# conexión ya se cobraron, así que no se pueden perder.
ALWAYS = ('users:subscription', 'sales:api_sync_offline')


class PlanGateMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        match = request.resolver_match
        if not request.organization or match.view_name in ALWAYS or request.user.is_superuser:
            return None
        app = match.app_names[0] if match.app_names else ''
        if app not in APPS and match.view_name != 'dashboard':
            return None
        level = access.level(request.organization)
        if level == 'full' or (level == 'basic' and app not in access.PRO_APPS):
            return None
        message = ('Tu prueba o tu plan venció.' if level == 'expired'
                   else 'Esta sección es del plan Profesional.')
        if '/api/' in request.path:
            return JsonResponse({'success': False, 'error': message}, status=402)
        if request.membership.role != 'admin_central':
            return render(request, 'billing/blocked.html', {'message': message}, status=402)
        messages.error(request, message)
        return redirect('billing:plan')
