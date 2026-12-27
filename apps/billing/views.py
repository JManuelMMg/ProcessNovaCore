"""«Mi plan»: el administrador central paga un mes con un link de pey."""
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
from apps.users.models import Organization
from core.permissions import permission_required, tenant_required

from . import pey
from .models import PlanPayment, paid_until
from .plans import PLANS
from .services import confirm_payment

logger = logging.getLogger(__name__)

# Para probar pey con dinero real desde la pantalla: solo lo puede pagar el superusuario.
TEST_AMOUNT = Decimal('1')


def payments_enabled() -> bool:
    # Sin el secreto el webhook rechaza todo: se cobraría sin registrar el pago.
    return bool(settings.PEY_API_KEY and settings.PEY_WEBHOOK_SECRET and settings.PUBLIC_BASE_URL)


def plan_admin(view):
    return login_required(tenant_required(permission_required('users_manage')(view)))


@transaction.atomic
def start_payment(organization, user, plan: str, amount: Decimal) -> PlanPayment:
    """El pago pendiente con su link; si ya hay uno igual, ese. Un `PeyError` no deja nada."""
    # El candado sobre el negocio evita dos links por un doble clic.
    Organization.objects.select_for_update(no_key=True).get(pk=organization.pk)
    payment = PlanPayment.objects.for_org(organization).filter(
        plan=plan, amount=amount, status='pending').exclude(link_url='').first()
    if payment:
        return payment
    payment = PlanPayment.objects.create(organization=organization, created_by=user, plan=plan, amount=amount)
    screen = settings.PUBLIC_BASE_URL + reverse('billing:plan')
    payment.link_id, payment.link_url = pey.create_link(
        amount, f'{screen}?pago={payment.pk}', screen, str(payment.pk))
    payment.save(update_fields=['link_id', 'link_url'])
    return payment


def _plan_url(payment):
    return f"{reverse('billing:plan')}?pago={payment.pk}"


@plan_admin
def plan(request):
    """Solo muestra: regresar de pey no activa nada."""
    payments = PlanPayment.objects.for_org(request.organization)
    selected = request.GET.get('pago', '')
    today = timezone.localdate()
    end = paid_until(request.organization)
    covered = payments.filter(status='paid', period_end__gte=today)
    return render(request, 'billing/plan.html', {
        'plans': PLANS,
        'payments': payments[:24],
        'selected': payments.filter(pk=selected).first() if selected.isdecimal() else None,
        'paid_until': end,
        'current': covered.filter(period_start__lte=today).order_by('-period_start').first(),
        'upcoming': covered.filter(period_start__gt=today).order_by('period_start'),
        'starts_on': end if end and end > today else None,
        'enabled': payments_enabled(),
        'team_email': TEAM_EMAIL,
    })


@require_POST
@plan_admin
def pay(request):
    key = request.POST.get('plan', '')
    amounts = {name: price for name, (_, price) in PLANS.items()}
    if request.user.is_superuser:
        amounts['prueba'] = TEST_AMOUNT
    if key not in amounts or not payments_enabled():
        messages.error(request, 'Ese plan no se puede pagar en línea. Escríbenos.')
        return redirect('billing:plan')
    try:
        payment = start_payment(request.organization, request.user, key, amounts[key])
    except pey.PeyError as error:
        logger.warning('No se pudo crear el link de pago: %s', error)
        messages.error(request, 'No se pudo crear el link de pago. Intenta de nuevo.')
        return redirect('billing:plan')
    return redirect(_plan_url(payment))


@require_POST
@plan_admin
def check(request, pk):
    """Por si el aviso de pey se perdió."""
    payment = get_object_or_404(
        PlanPayment.objects.for_org(request.organization).exclude(link_id=None), pk=pk)
    try:
        status = confirm_payment(payment)
    except pey.PeyError as error:
        logger.warning('No se pudo comprobar el pago %s: %s', payment.pk, error)
        messages.error(request, 'No se pudo consultar el pago. Intenta de nuevo.')
    else:
        if status == 'pending':
            messages.info(request, 'pey todavía no registra este pago.')
    return redirect(_plan_url(payment))
