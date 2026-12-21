from decimal import Decimal

from django import template
from django.utils.formats import number_format

register = template.Library()


@register.filter
def money(value):
    """$4,300.00, con el signo antes del peso."""
    value = value or 0
    text = number_format(abs(value), decimal_pos=2, use_l10n=True, force_grouping=True)
    return f'{"−" if value < 0 else ""}${text}'


@register.filter
def cents(value):
    """Lo mismo que `money`, para un importe en centavos enteros."""
    return money(Decimal(value or 0) / 100)
