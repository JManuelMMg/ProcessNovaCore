"""Las reglas de la suscripción que usan las vistas.

Un negocio sin suscripción registrada no tiene límites.
"""
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from apps.users.models import Branch, Membership, Organization, UserInvitation

from . import pey, plans
from .models import ACTIVE, PlanPayment, Subscription, add_months


def subscription_of(organization):
    if organization is None:
        return None
    return Subscription.objects.filter(organization=organization).first()


def start_trial(organization, plan='negocio', days=plans.TRIAL_DAYS):
    subscription, _ = Subscription.objects.get_or_create(
        organization=organization,
        defaults={'plan': plan, 'trial_ends': timezone.localdate() + timedelta(days=days - 1)},
    )
    return subscription


def next_period(subscription, period):
    """Primer y último día del siguiente periodo, a partir de lo ya cubierto."""
    today = timezone.localdate()
    covered = subscription.covered_until()
    start = max(covered + timedelta(days=1), today) if covered else today
    months = 12 if period == Subscription.YEARLY else 1
    return start, add_months(start, months) - timedelta(days=1)


def register_payment(subscription, period):
    """Suma un mes o un año a partir de lo que ya está cubierto."""
    subscription.period = period
    if subscription.cancelled_at and subscription.founder_since:
        subscription.founder_lost = True
    subscription.paid_until = next_period(subscription, period)[1]
    subscription.cancelled_at = None
    subscription.save(update_fields=['plan', 'period', 'paid_until', 'cancelled_at', 'founder_since',
                                     'founder_lost', 'updated_at'])
    return subscription


def gets_founder_price(subscription):
    """Fundador vigente, o primer pago de un negocio cuando quedan lugares."""
    if subscription and subscription.is_founder():
        return True
    first = not subscription or not (subscription.founder_since or subscription.founder_lost
                                     or subscription.paid_until or subscription.cancelled_at)
    return first and founder_spots_left() > 0


def amount_for(subscription, plan_key, period, founder):
    """Lo que cuesta pagar en línea un periodo de ese plan."""
    plan = plans.PLANS[plan_key]
    monthly = plan.founder if founder else plan.monthly
    if subscription:
        monthly += subscription.extras_for(plan_key) * plans.EXTRA_BRANCH_PRICE
    return Decimal(monthly * (plans.ANNUAL_MONTHS if period == Subscription.YEARLY else 1))


def can_change_to(subscription, plan_key):
    """Con un periodo pagado corriendo solo se renueva el mismo plan: cambiarlo lo hace el equipo."""
    return (not subscription or subscription.plan in (plan_key, plans.FREE)
            or subscription.status() != ACTIVE)


def free_plan_problem(subscription):
    """Por qué no puede pasar al plan gratis; cadena vacía si puede."""
    if not subscription or subscription.plan == plans.FREE:
        return 'Ese cambio no aplica a tu cuenta.'
    if subscription.status() == ACTIVE:
        return 'Puedes pasar al plan Gratis cuando termine lo que ya pagaste.'
    free = plans.PLANS[plans.FREE]
    organization = subscription.organization
    if (seats_used(organization) > free.users
            or Branch.objects.filter(organization=organization, is_active=True).count() > free.branches):
        return f'El plan Gratis admite {free.users} usuarios y {free.branches} sucursales: desactiva los que sobran.'
    return ''


@transaction.atomic
def use_free_plan(organization):
    """Deja al negocio en el plan gratis. Devuelve el motivo si no se pudo."""
    subscription = Subscription.objects.select_for_update().filter(organization=organization).first()
    problem = free_plan_problem(subscription)
    if not problem:
        if subscription.founder_since:
            subscription.founder_lost = True
        subscription.plan = plans.FREE
        subscription.trial_ends = subscription.cancelled_at = None
        subscription.save(update_fields=['plan', 'trial_ends', 'cancelled_at', 'founder_lost', 'updated_at'])
    return problem


def _same_amount(reported, expected: Decimal) -> bool:
    try:
        return Decimal(str(reported)) == expected
    except InvalidOperation:
        return False


def _apply(payment):
    """Lleva un pago confirmado a la suscripción. `False` si lo tiene que revisar una persona."""
    subscription = Subscription.objects.select_for_update().filter(
        organization_id=payment.organization_id).first()
    if payment.plan == 'prueba':
        plan_key = subscription.plan if subscription else plans.EXTRA_BRANCH_PLAN
    else:
        plan_key = payment.plan if payment.plan in plans.PLANS else plans.EXTRA_BRANCH_PLAN
    if not can_change_to(subscription, plan_key):
        return False
    if subscription is None:
        subscription = Subscription.objects.create(organization_id=payment.organization_id, plan=plan_key)
    if (payment.plan in plans.PLANS and not subscription.founder_since
            and payment.amount < amount_for(subscription, plan_key, payment.period, founder=False)):
        subscription.founder_since = timezone.localdate()
    subscription.plan = plan_key
    payment.period_start, payment.period_end = next_period(subscription, payment.period)
    register_payment(subscription, payment.period)
    return True


def confirm_payment(payment: PlanPayment) -> str:
    """Pregunta a pey y devuelve el estado en que queda el pago. Deja pasar `PeyError`."""
    if payment.status != 'pending':
        return payment.status
    # La consulta va fuera de la transacción: no se bloquea nada mientras pey contesta.
    link = pey.get_link(payment.link_id)
    if link.get('status') != 'PAID':
        return 'pending'
    with transaction.atomic():
        # Con el negocio bloqueado, dos pagos suyos encadenan sus periodos en vez de encimarlos.
        Organization.objects.select_for_update(no_key=True).get(pk=payment.organization_id)
        payment = PlanPayment.objects.get(pk=payment.pk)
        if payment.status != 'pending':
            return payment.status
        if _same_amount(link.get('amount'), payment.amount) and _apply(payment):
            payment.status = 'paid'
            payment.paid_at = timezone.now()
        else:
            payment.status = 'review'
        payment.save(update_fields=['status', 'period_start', 'period_end', 'paid_at'])
    return payment.status


def founder_spots_left():
    taken = Subscription.objects.filter(founder_since__isnull=False).count()
    return max(plans.FOUNDER_SPOTS - taken, 0)


def seats_used(organization, invitations=True):
    used = Membership.objects.filter(organization=organization, is_active=True).count()
    if invitations:
        used += UserInvitation.objects.filter(
            organization=organization, accepted=False, expires_at__gt=timezone.now(),
        ).count()
    return used


def can_add_user(organization, invitations=True):
    subscription = subscription_of(organization)
    limit = subscription.user_limit() if subscription else None
    return limit is None or seats_used(organization, invitations) < limit


def can_add_branch(organization):
    subscription = subscription_of(organization)
    if not subscription:
        return True
    return Branch.objects.filter(organization=organization, is_active=True).count() < subscription.branch_limit()


def limit_message(organization, what):
    plan = subscription_of(organization).plan_info.name
    return f'Tu plan {plan} ya no admite más {what}. Revisa «Mi plan» para cambiarlo.'


@transaction.atomic
def use_ai_question(organization):
    """Descuenta una pregunta del mes. `False` si ya no quedan."""
    subscription = Subscription.objects.select_for_update().filter(organization=organization).first()
    if not subscription:
        return True
    month = timezone.localdate().strftime('%Y-%m')
    if subscription.ai_month != month:
        subscription.ai_month, subscription.ai_used = month, 0
    if subscription.ai_used >= plans.AI_QUESTIONS_PER_MONTH:
        return False
    subscription.ai_used += 1
    subscription.save(update_fields=['ai_month', 'ai_used', 'updated_at'])
    return True
