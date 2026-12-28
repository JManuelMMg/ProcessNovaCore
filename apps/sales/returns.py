"""Devolución de parte de una venta: regresa mercancía y dinero (o baja el fiado)."""
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Sum
from django.utils import timezone

from apps.crm import credit, loyalty
from apps.crm.models import CreditEntry
from apps.finance.models import Income
from apps.inventory.models import Stock
from apps.inventory.services import move_stock, read_quantity
from apps.inventory.units import QuantityError

from . import register
from .models import Refund

CENT = Decimal('0.01')
ZERO = Decimal('0.00')


class ReturnError(ValueError):
    pass


def can_return(sale) -> bool:
    """Solo ventas de mostrador sin descuentos globales ni factura."""
    lines = sale.items.aggregate(total=Sum('total'))['total'] or ZERO
    return (sale.status == 'paid' and not sale.order_id and lines == sale.total
            and not sale.invoices.exists()
            and sale.items.filter(is_returned=False).exists())


def _value(item, returned):
    return (item.total * returned / item.quantity).quantize(CENT, rounding=ROUND_HALF_UP)


def give_back(sale, wanted, *, method, reason, user) -> Refund:
    """`wanted` es {id de renglón: cantidad capturada}. `sale` debe venir bloqueada."""
    if not can_return(sale):
        raise ReturnError('Esta venta no admite devolución parcial. Puedes cancelarla completa.')
    total = ZERO
    for item in sale.items.select_related('product', 'presentation').order_by('product_id', 'id'):
        raw = (wanted.get(item.pk) or '').strip()
        if not raw or raw == '0':
            continue
        try:
            quantity = read_quantity(item.product, item.presentation, raw)
        except QuantityError as error:
            raise ReturnError(f'{item.product.name}: {error}') from None
        returned = item.returned_quantity + quantity
        if returned > item.quantity:
            raise ReturnError(f'{item.product.name}: no puedes devolver más de lo vendido.')
        total += _value(item, returned) - _value(item, item.returned_quantity)
        stocks = Stock.objects.for_org(sale.organization).select_for_update().filter(product=item.product)
        if sale.branch:
            stocks = stocks.filter(branch=sale.branch)
        stock = stocks.order_by('pk').first()
        if stock:
            move_stock(stock, 'return', (quantity * item.unit_factor).quantize(Decimal('0.001')),
                       user=user, reference=f'Devolución venta #{sale.number}')
        item.returned_quantity = returned
        item.is_returned = returned == item.quantity
        # `update` para no recalcular importes de la línea vendida.
        type(item).objects.filter(pk=item.pk).update(
            returned_quantity=returned, is_returned=item.is_returned)
    if total <= 0:
        raise ReturnError('Escribe cuánto se devuelve.')

    # Primero se descuenta de lo que se fió en esta venta; el resto se entrega en dinero.
    off_debt = ZERO
    if sale.customer and sale.credit_amount:
        customer = credit.lock(sale.customer)
        fiado = CreditEntry.objects.filter(sale=sale).aggregate(total=Sum('amount'))['total'] or ZERO
        off_debt = max(ZERO, min(total, fiado, credit.balance(customer)))
        if off_debt:
            CreditEntry.objects.create(
                organization=sale.organization, customer=customer, sale=sale, branch=sale.branch,
                kind='cancel', amount=-off_debt, created_by=user)
    money = total - off_debt
    refunded = sale.refunds.aggregate(total=Sum('amount'))['total'] or ZERO
    loyalty.adjust_for_return(sale, refunded, refunded + total)
    refund = Refund.objects.create(
        organization=sale.organization, sale=sale, reason=reason, amount=total,
        refund_method=method, created_by=user)
    if money > 0:
        register.add_move(sale.organization, sale.branch, 'cancel', method, -money, user,
                          sale=sale, note=f'Devolución {sale.number}'[:200])
        Income.objects.create(
            organization=sale.organization, sale=sale, customer=sale.customer, branch=sale.branch,
            created_by=user, type='refund', amount=-money,
            description=f'Devolución de venta {sale.number}', date=timezone.localdate(),
            reference=sale.number)
    return refund
