"""Las reglas de la suscripción que usan las vistas.

Un negocio sin suscripción registrada no tiene límites.
"""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.users.models import Branch, Membership, UserInvitation

from . import plans
from .models import Subscription, add_months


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


def register_payment(subscription, period):
    """Suma un mes o un año a partir de lo que ya está cubierto."""
    today = timezone.localdate()
    covered = subscription.covered_until()
    start = max(covered + timedelta(days=1), today) if covered else today
    months = 12 if period == Subscription.YEARLY else 1
    subscription.period = period
    if subscription.cancelled_at and subscription.founder_since:
        subscription.founder_lost = True
    subscription.paid_until = add_months(start, months) - timedelta(days=1)
    subscription.cancelled_at = None
    subscription.save(update_fields=['period', 'paid_until', 'cancelled_at', 'founder_lost', 'updated_at'])
    return subscription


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
