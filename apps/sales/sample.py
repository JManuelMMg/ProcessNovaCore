"""Una venta de mentira para la vista previa del ticket. No se guarda nada."""
from decimal import Decimal
from types import SimpleNamespace as Fake

from django.utils import timezone


def sample_sale(request):
    def item(name, quantity, price):
        return Fake(product=Fake(name=name, base_unit='pza'), quantity=Decimal(quantity), presentation_id=None,
                    unit_label='pza', unit_price=Decimal(price), total=Decimal(quantity) * Decimal(price))

    items = [item('Producto de ejemplo', '2', '18.00'), item('Otro producto', '1', '45.50')]
    sale = Fake(number='VEN-EJEMPLO', id=0, status='paid', created_at=timezone.now(), branch=request.branch,
                created_by=request.user, customer=Fake(name='Cliente de ejemplo'), refunded_amount=0,
                discount=0, total=Decimal('81.50'), tax=Decimal('11.24'), change_amount=Decimal('18.50'))
    return {'sale': sale, 'items': items,
            'payments': [Fake(get_method_display='Efectivo', amount=Decimal('100'))]}
