"""Un cobro real y pequeño para probar pey de principio a fin (no hay ambiente de pruebas)."""
from decimal import Decimal, InvalidOperation

from django.core.management.base import BaseCommand, CommandError

from apps.billing import pey
from apps.billing.views import payments_enabled, start_payment
from apps.users.models import Organization

# Es dinero real: el tope evita un cobro grande por error de dedo.
MAXIMUM = Decimal('20')


class Command(BaseCommand):
    help = 'Crea un link de pago pequeño para probar pey. Al pagarse cuenta como un mes.'

    def add_arguments(self, parser):
        parser.add_argument('organization_id', type=int)
        parser.add_argument('--monto', default='0.01')

    def handle(self, *args, organization_id, monto, **options):
        try:
            amount = Decimal(monto)
            valid = 0 < amount <= MAXIMUM and amount == amount.quantize(Decimal('0.01'))
        except InvalidOperation:
            valid = False
        if not valid:
            raise CommandError(f'El monto va de 0.01 a {MAXIMUM}, con dos decimales como máximo.')
        if not payments_enabled():
            raise CommandError('Faltan PEY_API_KEY, PEY_WEBHOOK_SECRET o PUBLIC_BASE_URL.')
        organization = Organization.objects.filter(pk=organization_id).first()
        if organization is None:
            raise CommandError(f'No existe el negocio {organization_id}.')
        try:
            payment = start_payment(organization, None, 'prueba', amount)
        except pey.PeyError as error:
            raise CommandError(f'pey no creó el link: {error}')
        self.stdout.write(f'Pago {payment.pk} de {organization.name} por ${amount}: {payment.link_url}')
