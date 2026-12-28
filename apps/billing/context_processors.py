from django.utils import timezone

from .models import GRACE, READONLY, TRIAL


def plan_notice(request):
    """El aviso que acompaña a todas las pantallas cuando la suscripción pide atención."""
    subscription = getattr(request, 'subscription', None)
    if not subscription or not request.user.is_authenticated:
        return {}
    status = subscription.status()
    if status == READONLY:
        return {'plan_notice': 'Tu cuenta está en solo lectura: puedes consultar y exportar, pero no vender ni registrar cambios.'}
    if status == GRACE:
        return {'plan_notice': f'Tu pago está pendiente. El {subscription.cutoff():%d/%m/%Y} es el último día para seguir vendiendo.'}
    if status == TRIAL and (subscription.trial_ends - timezone.localdate()).days <= 3:
        return {'plan_notice': f'Tu prueba termina el {subscription.trial_ends:%d/%m/%Y}.'}
    return {}
