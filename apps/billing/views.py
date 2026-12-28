"""«Mi plan»: el administrador central ve su plan y paga con un link de pey."""
import logging
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.users.emails import TEAM_EMAIL
from apps.users.models import Branch, Organization
from core.permissions import permission_required, tenant_required

from . import pey, plans, services
from .models import STATUS_LABELS, PlanPayment, Subscription

logger = logging.getLogger(__name__)

# Para probar pey con dinero real desde la pantalla: solo lo puede pagar el superusuario.
TEST_AMOUNT = Decimal('1')


def payments_enabled() -> bool:
    # Sin el secreto el webhook rechaza todo: se cobraría sin registrar el pago.
    return bool(settings.PEY_API_KEY and settings.PEY_WEBHOOK_SECRET and settings.PUBLIC_BASE_URL)


def plan_admin(view):
    return login_required(tenant_required(permission_required('users_manage')(view)))


@transaction.atomic
def start_payment(organization, user, plan: str, amount: Decimal,
                  period: str = Subscription.MONTHLY) -> PlanPayment:
    """El pago pendiente con su link; si ya hay uno igual, ese. Un `PeyError` no deja nada."""
    # El candado sobre el negocio evita dos links por un doble clic.
    Organization.objects.select_for_update(no_key=True).get(pk=organization.pk)
    payment = PlanPayment.objects.for_org(organization).filter(
        plan=plan, period=period, amount=amount, status='pending').exclude(link_url='').first()
    if payment:
        return payment
    payment = PlanPayment.objects.create(organization=organization, created_by=user, plan=plan, period=period,
                                         amount=amount)
    screen = settings.PUBLIC_BASE_URL + reverse('billing:plan')
    payment.link_id, payment.link_url = pey.create_link(
        amount, f'{screen}?pago={payment.pk}', screen, str(payment.pk))
    payment.save(update_fields=['link_id', 'link_url'])
    return payment


def _plan_url(payment):
    return f"{reverse('billing:plan')}?pago={payment.pk}"


def _offers(subscription):
    """Las tarjetas de planes con lo que pagaría este negocio."""
    founder = services.gets_founder_price(subscription)
    return [{
        'plan': plan,
        'free': plan.key == plans.FREE,
        'founder': founder and plan.key != plans.FREE,
        'monthly': services.amount_for(subscription, plan.key, Subscription.MONTHLY, founder),
        'yearly': services.amount_for(subscription, plan.key, Subscription.YEARLY, founder),
        'allowed': services.can_change_to(subscription, plan.key),
    } for plan in plans.PLANS.values()]


@plan_admin
def plan(request):
    """Solo muestra: regresar de pey no activa nada."""
    organization = request.organization
    payments = PlanPayment.objects.for_org(organization)
    selected = request.GET.get('pago', '')
    subscription = services.subscription_of(organization)
    context = {
        'subscription': subscription,
        'offers': _offers(subscription),
        'payments': payments[:24],
        'selected': payments.filter(pk=selected).first() if selected.isdecimal() else None,
        'enabled': payments_enabled(),
        'team_email': TEAM_EMAIL,
        'can_use_free': not services.free_plan_problem(subscription),
    }
    if subscription:
        status = subscription.status()
        context.update(
            status_label=STATUS_LABELS[status],
            users=services.seats_used(organization), user_limit=subscription.user_limit(),
            branches=Branch.objects.filter(organization=organization, is_active=True).count(),
            branch_limit=subscription.branch_limit(),
            ai_limit=plans.AI_QUESTIONS_PER_MONTH if subscription.has_feature('ai') else 0,
        )
    return render(request, 'billing/plan.html', context)


@require_POST
@plan_admin
def pay(request):
    key = request.POST.get('plan', '')
    period = request.POST.get('period', Subscription.MONTHLY)
    subscription = services.subscription_of(request.organization)
    amount = None
    if key == 'prueba' and request.user.is_superuser:
        amount, period = TEST_AMOUNT, Subscription.MONTHLY
    elif key in plans.PLANS and key != plans.FREE and period in dict(Subscription.PERIODS):
        if not services.can_change_to(subscription, key):
            messages.error(request, 'Para cambiar de plan antes de que termine lo pagado, escríbenos.')
            return redirect('billing:plan')
        amount = services.amount_for(subscription, key, period, services.gets_founder_price(subscription))
    if amount is None or not payments_enabled():
        messages.error(request, 'Ese plan no se puede pagar en línea. Escríbenos.')
        return redirect('billing:plan')
    try:
        payment = start_payment(request.organization, request.user, key, amount, period)
    except pey.PeyError as error:
        logger.warning('No se pudo crear el link de pago: %s', error)
        messages.error(request, 'No se pudo crear el link de pago. Intenta de nuevo.')
        return redirect('billing:plan')
    return redirect(_plan_url(payment))


@require_POST
@plan_admin
def free(request):
    problem = services.use_free_plan(request.organization)
    if problem:
        messages.error(request, problem)
    else:
        messages.success(request, 'Listo: tu negocio está en el plan Gratis.')
    return redirect('billing:plan')


@require_POST
@plan_admin
def check(request, pk):
    """Por si el aviso de pey se perdió."""
    payment = get_object_or_404(
        PlanPayment.objects.for_org(request.organization).exclude(link_id=None), pk=pk)
    try:
        status = services.confirm_payment(payment)
    except pey.PeyError as error:
        logger.warning('No se pudo comprobar el pago %s: %s', payment.pk, error)
        messages.error(request, 'No se pudo consultar el pago. Intenta de nuevo.')
    else:
        if status == 'pending':
            messages.info(request, 'pey todavía no registra este pago.')
    return redirect(_plan_url(payment))
