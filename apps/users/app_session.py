"""App instalada en PC o Android: no pide entrar de nuevo mientras se use."""
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.views.decorators.http import require_POST

APP_SESSION_AGE = 60 * 60 * 24 * 30  # 30 días sin uso


@login_required
@require_POST
def extend(request):
    # Las cuentas de soporte ven datos de otros: conservan la sesión corta.
    if not (request.user.is_staff or request.user.is_superuser):
        request.session.set_expiry(APP_SESSION_AGE)
    return HttpResponse(status=204)
