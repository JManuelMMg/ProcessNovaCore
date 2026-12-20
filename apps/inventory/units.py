"""Catálogo de unidades, lectura y formato de cantidades."""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

MAX_QUANTITY = Decimal('999999999.999')
THOUSANDTH = Decimal('0.001')


@dataclass(frozen=True)
class Unit:
    code: str
    label: str
    decimals: bool
    sat_key: str


UNITS: dict[str, Unit] = {unit.code: unit for unit in (
    Unit('pza', 'Pieza', False, 'H87'),
    Unit('par', 'Par', False, 'PR'),
    Unit('juego', 'Juego', False, 'SET'),
    Unit('caja', 'Caja', False, 'XBX'),
    Unit('paquete', 'Paquete', False, 'XPK'),
    Unit('bolsa', 'Bolsa', False, 'XBG'),
    Unit('manojo', 'Manojo', False, 'XBH'),
    Unit('rollo', 'Rollo', False, 'XRO'),
    Unit('saco', 'Saco/Bulto', False, 'XSA'),
    Unit('kg', 'Kilogramo', True, 'KGM'),
    Unit('L', 'Litro', True, 'LTR'),
    Unit('m', 'Metro', True, 'MTR'),
    Unit('m3', 'Metro cúbico', True, 'MTQ'),
)}

UNIT_CHOICES: list[tuple[str, str]] = [(unit.code, unit.label) for unit in UNITS.values()]

# Unidades que solo sirven para capturar: unidad -> (unidad base, divisor).
_CAPTURE_UNITS = {'g': ('kg', Decimal('1000')), 'ml': ('L', Decimal('1000'))}


class QuantityError(ValueError):
    """Cantidad no válida; el mensaje se puede mostrar al usuario."""


def capture_units_for(unit_code: str) -> list[str]:
    """Unidades de captura (g, ml) que admite una unidad base."""
    return [capture for capture, (base, _) in _CAPTURE_UNITS.items() if base == unit_code]


def parse_quantity(raw, unit_code: str, capture: str | None = None) -> Decimal:
    """Devuelve la cantidad en la unidad base, redondeada a 3 decimales."""
    # Las unidades llegan de peticiones externas: pueden no ser texto.
    unit = UNITS.get(unit_code) if isinstance(unit_code, str) else None
    if unit is None:
        raise QuantityError('Unidad desconocida.')

    divisor = Decimal('1')
    if capture is not None:
        base_code, divisor = (_CAPTURE_UNITS.get(capture, (None, divisor))
                              if isinstance(capture, str) else (None, divisor))
        if base_code != unit_code:
            raise QuantityError(f'Unidad de captura no válida para un producto en {unit.label}.')

    try:
        value = Decimal(str(raw).strip().replace(',', '.'))
    except (InvalidOperation, ValueError, RecursionError):
        raise QuantityError('Escribe una cantidad válida.') from None
    if not value.is_finite():
        raise QuantityError('Escribe una cantidad válida.')
    if value <= 0:
        raise QuantityError('La cantidad debe ser mayor que cero.')
    # Se compara antes de operar para que un número enorme no desborde el contexto.
    if value > MAX_QUANTITY * divisor:
        raise QuantityError('La cantidad es demasiado grande.')

    quantity = (value / divisor).quantize(THOUSANDTH, rounding=ROUND_HALF_UP)
    if quantity <= 0:
        raise QuantityError('La cantidad mínima es 0.001.')
    if not unit.decimals and quantity != quantity.to_integral_value():
        raise QuantityError(f'La unidad {unit.label} solo admite cantidades enteras.')
    return quantity


def format_quantity(value: Decimal) -> str:
    """Texto sin ceros sobrantes ni notación científica: 2.000 -> '2'."""
    text = format(value, 'f')
    return text.rstrip('0').rstrip('.') if '.' in text else text
