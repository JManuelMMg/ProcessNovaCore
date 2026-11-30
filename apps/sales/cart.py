"""Construcción de líneas de venta: presentaciones, precios, cantidades y montos."""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.db.models import Q

from apps.inventory.models import Product, ProductPresentation
from apps.inventory.units import MAX_QUANTITY, THOUSANDTH, QuantityError, parse_quantity

from .pricing import CENT, line_amounts, quantity_for_amount

WHOLESALE_DISCOUNT_RATE = Decimal('0.10')
# Máximo que cabe en SaleItem.unit_price.
MAX_UNIT_PRICE = Decimal('99999999.99')
MAX_CODE_LENGTH = 255


@dataclass(frozen=True)
class LineSpec:
    """Línea lista para guardarse: lo que se vende, a qué precio y cuánto stock mueve."""

    product: Product
    presentation: ProductPresentation | None
    quantity: Decimal
    unit_label: str
    unit_factor: Decimal
    unit_price: Decimal
    tax_rate: Decimal
    requested_amount: Decimal | None

    @property
    def base_quantity(self) -> Decimal:
        """Cantidad en la unidad base del producto: la que mueve stock."""
        return (self.quantity * self.unit_factor).quantize(THOUSANDTH, rounding=ROUND_HALF_UP)


def resolve_code(organization, code: str) -> tuple[Product, ProductPresentation | None] | None:
    """Busca un código escaneado: primero presentaciones, luego código o SKU de producto."""
    if not isinstance(code, str):
        return None
    code = code.strip()
    # Un código con caracteres de control o sin fin no existe y la base lo rechazaría.
    if not code or len(code) > MAX_CODE_LENGTH or not code.isprintable():
        return None
    presentation = ProductPresentation.objects.for_org(organization).filter(
        barcode__iexact=code, is_active=True,
        product__organization=organization, product__is_active=True,
    ).select_related('product').order_by('pk').first()
    if presentation:
        return presentation.product, presentation
    product = Product.objects.for_org(organization).filter(
        Q(barcode__iexact=code) | Q(sku__iexact=code), is_active=True,
    ).first()
    return (product, None) if product else None


def unit_price_for(product, presentation, sale_type) -> Decimal:
    """Precio, con impuesto incluido, de una unidad vendida (pieza, kilo, caja...)."""
    if presentation is not None and presentation.price is not None:
        # Una presentación con precio propio no recibe descuento de mayoreo.
        price = presentation.price
    else:
        factor = presentation.factor if presentation is not None else Decimal('1')
        price = factor * product.price
        if sale_type == 'wholesale':
            price *= Decimal('1') - WHOLESALE_DISCOUNT_RATE
    return price.quantize(CENT, rounding=ROUND_HALF_UP)


def check_available(product, presentation) -> None:
    """El producto y su presentación deben seguir a la venta."""
    if not product.is_active:
        raise QuantityError(f'{product.name} ya no está disponible para la venta.')
    if presentation is None:
        return
    if presentation.product_id != product.pk or not presentation.is_active:
        raise QuantityError(f'La presentación de {product.name} no está disponible.')


def read_quantity(product, presentation, raw, capture_unit=None) -> Decimal:
    """Lee una cantidad capturada, en la unidad que se vende."""
    capture = None if capture_unit in (None, '') else capture_unit
    if presentation is None:
        return parse_quantity(raw, product.base_unit, capture)
    if capture is not None:
        raise QuantityError('Una presentación no admite unidad de captura.')
    quantity = parse_quantity(raw, 'm')  # Cualquier unidad con decimales: se valida abajo.
    if quantity != quantity.to_integral_value():
        raise QuantityError('Las presentaciones solo admiten cantidades enteras.')
    return quantity


def _check_line(line: LineSpec) -> LineSpec:
    """Rechaza líneas que no caben en la base o que parten una pieza."""
    if line.unit_price > MAX_UNIT_PRICE:
        raise QuantityError('El precio es demasiado grande.')
    try:
        base = line.base_quantity
    except InvalidOperation:
        raise QuantityError('La cantidad es demasiado grande.') from None
    if base <= 0:
        raise QuantityError('La cantidad mínima es 0.001.')
    if base > MAX_QUANTITY:
        raise QuantityError('La cantidad es demasiado grande.')
    if not line.product.unit.decimals and base != base.to_integral_value():
        raise QuantityError(f'{line.product.name} solo admite unidades enteras.')
    line_amounts(line.unit_price, line.quantity, line.tax_rate,
                 requested_amount=line.requested_amount)
    return line


def _read_money(raw) -> Decimal:
    if isinstance(raw, (int, float, str, Decimal)) and not isinstance(raw, bool):
        try:
            return Decimal(str(raw).strip().replace(',', '.'))
        except (InvalidOperation, ValueError):
            pass
    raise QuantityError('Escribe un monto válido.')


def build_line(product, *, presentation=None, quantity=None, capture_unit=None, amount=None,
               sale_type='pos') -> LineSpec:
    """Arma una línea por cantidad (1 si no se indica) o por monto."""
    check_available(product, presentation)
    unit_price = unit_price_for(product, presentation, sale_type)
    requested_amount = None

    if amount is None:
        if quantity is None and capture_unit in (None, ''):
            quantity = 1
        quantity = read_quantity(product, presentation, quantity, capture_unit)
    else:
        if presentation is not None or not product.unit.decimals:
            raise QuantityError(
                'La venta por monto solo aplica a productos por peso o medida, sin presentación.'
            )
        if quantity is not None or capture_unit not in (None, ''):
            raise QuantityError('Indica una cantidad o un monto, no ambos.')
        amount = _read_money(amount)
        quantity = quantity_for_amount(amount, unit_price)  # Valida también el monto.
        requested_amount = amount.quantize(CENT, rounding=ROUND_HALF_UP)

    return _check_line(LineSpec(
        product=product,
        presentation=presentation,
        quantity=quantity,
        unit_label=presentation.name if presentation else product.base_unit,
        unit_factor=presentation.factor if presentation else Decimal('1'),
        unit_price=unit_price,
        tax_rate=product.effective_tax_rate,
        requested_amount=requested_amount,
    ))


def change_quantity(item, quantity, capture_unit=None) -> LineSpec:
    """Línea guardada con otra cantidad: conserva su precio y deja de ser por monto."""
    check_available(item.product, item.presentation)
    return _check_line(LineSpec(
        product=item.product,
        presentation=item.presentation,
        quantity=read_quantity(item.product, item.presentation, quantity, capture_unit),
        unit_label=item.unit_label,
        unit_factor=item.unit_factor,
        unit_price=item.unit_price,
        tax_rate=item.tax_rate,
        requested_amount=None,
    ))
