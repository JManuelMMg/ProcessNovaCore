"""Filtros para mostrar cantidades y precios sin ceros sobrantes."""
from decimal import Decimal, InvalidOperation

from django import template

from ..units import format_quantity

register = template.Library()


def _decimal(value) -> Decimal | None:
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


@register.filter
def qty(value):
    """2.000 -> '2', 0.139000 -> '0.139'. Lo que no es un número queda como texto."""
    if value is None:
        return ''
    number = _decimal(value)
    # Como texto: Django no puede localizar un Decimal NaN o infinito.
    return str(value) if number is None else format_quantity(number)


@register.filter
def unit_price(value):
    """Precio con al menos dos decimales: 100.000000 -> '100.00', 0.862069 queda completo."""
    if value is None:
        return ''
    number = _decimal(value)
    if number is None:
        return str(value)
    whole, _, fraction = format(number, 'f').partition('.')
    return f"{whole}.{fraction.rstrip('0').ljust(2, '0')}"
