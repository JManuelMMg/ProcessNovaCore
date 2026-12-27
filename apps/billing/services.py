"""Cuándo un pago quedó hecho. Lo usan el webhook y «Comprobar pago»."""
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from apps.users.models import Organization

from . import pey
from .models import PlanPayment, add_month, paid_until


def _same_amount(reported, expected: Decimal) -> bool:
    try:
        return Decimal(str(reported)) == expected
    except InvalidOperation:
        return False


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
        if not _same_amount(link.get('amount'), payment.amount):
            payment.status = 'review'
            payment.save(update_fields=['status'])
            return 'review'
        today = timezone.localdate()
        payment.period_start = max(today, paid_until(payment.organization) or today)
        payment.period_end = add_month(payment.period_start)
        payment.status = 'paid'
        payment.paid_at = timezone.now()
        payment.save(update_fields=['status', 'period_start', 'period_end', 'paid_at'])
    return 'paid'
