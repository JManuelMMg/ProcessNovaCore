"""Cálculo de líneas con IVA incluido.

static/js/pos-math.js repite estas reglas para la caja sin conexión:
cualquier cambio se hace en ambos archivos.
"""
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import NamedTuple

from apps.inventory.units import MAX_QUANTITY, THOUSANDTH, QuantityError

CENT = Decimal('0.01')
MAX_MONEY = Decimal('9999999999.99')
MAX_TAX_RATE = Decimal('999.99')


class LineAmounts(NamedTuple):
    subtotal: Decimal
    tax: Decimal
    total: Decimal


def _read(value, step: Decimal, maximum: Decimal, name: str) -> Decimal:
    """Valida un Decimal (o entero) no negativo y lo redondea al paso indicado."""
    if isinstance(value, int) and not isinstance(value, bool):
        value = Decimal(value)
    if not isinstance(value, Decimal) or not value.is_finite() or value < 0:
        raise QuantityError(f'{name}: valor no válido.')
    try:
        rounded = value.quantize(step, rounding=ROUND_HALF_UP)
    except InvalidOperation:
        raise QuantityError(f'{name}: el valor es demasiado grande.') from None
    if rounded > maximum:
        raise QuantityError(f'{name}: el valor es demasiado grande.')
    return abs(rounded)  # Evita el -0.00.


def _read_amount(value) -> Decimal:
    amount = _read(value, CENT, MAX_MONEY, 'Monto')
    if amount <= 0:
        raise QuantityError('El monto debe ser mayor que cero.')
    return amount


def line_amounts(unit_price, quantity, tax_rate, discount=Decimal('0'),
                 requested_amount=None) -> LineAmounts:
    """Importes de una línea; el precio incluye impuesto y tax_rate es porcentaje.

    En una venta por monto el total es exactamente ese monto y no admite descuento.
    """
    price = _read(unit_price, CENT, MAX_MONEY, 'Precio')
    quantity = _read(quantity, THOUSANDTH, MAX_QUANTITY, 'Cantidad')
    rate = _read(tax_rate, CENT, MAX_TAX_RATE, 'Impuesto')
    discount = _read(discount, CENT, MAX_MONEY, 'Descuento')

    if requested_amount is None:
        gross = _read(price * quantity, CENT, MAX_MONEY, 'Importe')
        if discount > gross:
            raise QuantityError('El descuento no puede ser mayor que el importe.')
        total = gross - discount
    else:
        total = _read_amount(requested_amount)
        if discount:
            raise QuantityError('Una venta por monto no admite descuento.')

    subtotal = (total * 100 / (100 + rate)).quantize(CENT, rounding=ROUND_HALF_UP)
    return LineAmounts(subtotal, total - subtotal, total)


def quantity_for_amount(amount, unit_price) -> Decimal:
    """Cantidad, a 3 decimales, que se entrega por un monto."""
    amount = _read_amount(amount)
    price = _read(unit_price, CENT, MAX_MONEY, 'Precio')
    if price <= 0:
        raise QuantityError('El producto no tiene un precio válido.')
    quantity = _read(amount / price, THOUSANDTH, MAX_QUANTITY, 'Cantidad')
    if quantity <= 0:
        raise QuantityError('El monto no alcanza para la cantidad mínima.')
    return quantity


def item_amounts(unit_price, quantity, tax_rate, discount, price_includes_tax,
                 requested_amount=None) -> LineAmounts:
    """Importes de una línea guardada (venta o pedido).

    Las anteriores a los precios con impuesto incluido lo suman encima del precio.
    """
    unit_price, quantity, tax_rate, discount = (
        Decimal(str(value)) for value in (unit_price, quantity, tax_rate, discount)
    )
    if price_includes_tax:
        if requested_amount is not None:
            requested_amount = Decimal(str(requested_amount))
        return line_amounts(unit_price, quantity, tax_rate, discount, requested_amount)
    base = unit_price * quantity - discount
    subtotal = base.quantize(CENT, rounding=ROUND_HALF_UP)
    tax = (base * tax_rate / 100).quantize(CENT, rounding=ROUND_HALF_UP)
    return LineAmounts(subtotal, tax, subtotal + tax)
