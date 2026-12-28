"""Qué puede usar un negocio según su prueba y sus pagos.

Un negocio sin `trial_ends` (los que ya existían) no tiene límites. El soporte le pone
fecha en la consola cuando deba empezar a pagar.
"""
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from apps.users.models import Membership, UserInvitation

from .models import PlanPayment

TRIAL_DAYS = 14
GRACE_DAYS = 3
BASIC_USERS = 5
# Módulos (claves de `MODULE_PERMISSIONS`) y apps que solo trae el plan Profesional.
PRO_MODULES = ('logistics', 'hr', 'hr_view', 'hr_create', 'hr_edit', 'ai')
PRO_APPS = ('logistics', 'hr', 'ai_engine')


def payments_enabled() -> bool:
    # Sin el secreto el webhook rechaza todo: se cobraría sin registrar el pago.
    return bool(settings.PEY_API_KEY and settings.PEY_WEBHOOK_SECRET and settings.PUBLIC_BASE_URL)


def level(organization) -> str:
    """'full', 'basic' o 'expired'."""
    # Si no se puede cobrar en línea no se bloquea a nadie: no tendría cómo pagar.
    if not organization or not organization.trial_ends or not payments_enabled():
        return 'full'
    today = timezone.localdate()
    covering = PlanPayment.objects.for_org(organization).filter(
        status='paid', plan__in=('basico', 'profesional'),
        period_start__lte=today, period_end__gte=today - timedelta(days=GRACE_DAYS),
    )
    plans = set(covering.values_list('plan', flat=True))
    if 'profesional' in plans or today <= organization.trial_ends:
        return 'full'
    return 'basic' if plans else 'expired'


def has_free_seat(organization, *, counting_invites=True) -> bool:
    if level(organization) != 'basic':
        return True
    used = Membership.objects.filter(organization=organization, is_active=True).count()
    if counting_invites:
        used += sum(1 for invite in UserInvitation.objects.filter(
            organization=organization, accepted=False) if invite.is_valid)
    return used < BASIC_USERS


SEATS_MESSAGE = (f'El plan Básico permite {BASIC_USERS} usuarios. '
                 'Desactiva uno o cambia al plan Profesional en «Mi plan».')
