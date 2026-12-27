"""El aviso de pey. No hay sesión ni CSRF: la autenticidad la da la firma (Standard Webhooks)."""
import logging

from django.conf import settings
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from standardwebhooks.webhooks import Webhook

from .models import PlanPayment
from .pey import PeyError
from .services import confirm_payment

logger = logging.getLogger(__name__)


@csrf_exempt
@require_POST
def pey_webhook(request):
    try:
        event = Webhook(settings.PEY_WEBHOOK_SECRET).verify(request.body, dict(request.headers))
    except Exception:
        # Sin secreto, firma mala, hora vieja o cuerpo ilegible: nada se toca.
        logger.warning('Webhook de pey rechazado')
        return HttpResponse(status=400)

    if not (isinstance(event, dict) and event.get('type') == 'payment_link.status_updated'
            and event.get('status') == 'PAID'):
        return HttpResponse()

    link_id = event.get('paymentLinkId')
    payment = (PlanPayment.objects.filter(link_id=link_id).first()
               if isinstance(link_id, str) and link_id else None)
    if payment is None:
        logger.warning('Webhook de pey para un link desconocido')
        return HttpResponse()

    try:
        status = confirm_payment(payment)
    except PeyError as error:
        logger.warning('No se pudo confirmar el pago %s: %s', payment.pk, error)
        return HttpResponse(status=500)
    if status == 'pending':
        # El aviso dice pagado y la consulta todavía no: con un error pey reintenta.
        logger.warning('pey aún no da por pagado el pago %s', payment.pk)
        return HttpResponse(status=500)
    if status == 'review':
        logger.error('El pago %s quedó por revisar: el monto no coincide', payment.pk)
    return HttpResponse()
