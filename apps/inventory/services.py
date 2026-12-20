"""Operaciones de stock. El stock se guarda siempre en la unidad base del producto."""
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction

from .models import Product, ProductPresentation, Stock, StockMovement
from .units import MAX_QUANTITY, THOUSANDTH, QuantityError, format_quantity, parse_quantity


class StockError(ValueError):
    """No hay stock suficiente; el mensaje se puede mostrar al usuario."""

    def __init__(self, product: Product, available: Decimal):
        self.product = product
        self.available = available
        super().__init__(
            f'Stock insuficiente para {product.name}. Disponible: {format_quantity(available)}'
        )


def barcode_in_use(organization, code, *, exclude_product=None, exclude_presentation=None) -> bool:
    """Indica si un producto o presentación de la organización ya usa ese código.

    Compara como la caja al escanear: sin espacios alrededor ni distinguir mayúsculas.
    `exclude_product` ignora el producto y sus presentaciones: quien lo guarda completo
    debe comprobar que no se repitan entre sí. `exclude_presentation` ignora solo esa.
    """
    code = (code or '').strip()
    if not code:
        return False
    products = Product.objects.for_org(organization).filter(barcode__iexact=code)
    presentations = ProductPresentation.objects.for_org(organization).filter(barcode__iexact=code)
    if exclude_product is not None and exclude_product.pk:
        products = products.exclude(pk=exclude_product.pk)
        presentations = presentations.exclude(product=exclude_product)
    if exclude_presentation is not None and exclude_presentation.pk:
        presentations = presentations.exclude(pk=exclude_presentation.pk)
    return products.exists() or presentations.exists()


def read_quantity(product, presentation, raw, capture_unit=None) -> Decimal:
    """Lee una cantidad capturada, en la unidad que se vende o se recibe."""
    capture = None if capture_unit in (None, '') else capture_unit
    if presentation is None:
        return parse_quantity(raw, product.base_unit, capture)
    if capture is not None:
        raise QuantityError('Una presentación no admite unidad de captura.')
    quantity = parse_quantity(raw, 'm')  # Cualquier unidad con decimales: se valida abajo.
    if quantity != quantity.to_integral_value():
        raise QuantityError('Las presentaciones solo admiten cantidades enteras.')
    return quantity


def lock_stock(organization, branch, needs: dict[Product, Decimal]) -> dict[Product, Stock]:
    """Bloquea el stock de cada producto y comprueba que alcance.

    `needs` es el total por producto, sumando todas sus líneas. Debe llamarse dentro
    de una transacción: el bloqueo dura hasta que termine.
    """
    stocks = {}
    # Siempre en el mismo orden, para que dos cobros simultáneos no se bloqueen entre sí.
    for product, quantity in sorted(needs.items(), key=lambda need: need[0].pk):
        stock = Stock.objects.for_org(organization).select_for_update().filter(
            product=product, branch=branch,
        ).order_by('pk').first()
        available = stock.quantity if stock else Decimal('0')
        if not stock or available < quantity:
            raise StockError(product, available)
        stocks[product] = stock
    return stocks


def _entry_base_quantity(product, presentation, raw, capture_unit) -> Decimal:
    """Convierte lo capturado en una entrada a la unidad base del producto."""
    if presentation is not None and presentation.product_id != product.pk:
        raise QuantityError(f'La presentación no es de {product.name}.')
    quantity = read_quantity(product, presentation, raw, capture_unit)
    if presentation is None:
        return quantity
    base = quantity * presentation.factor
    if base > MAX_QUANTITY:
        raise QuantityError('La cantidad es demasiado grande.')
    base = base.quantize(THOUSANDTH, rounding=ROUND_HALF_UP)
    if base <= 0:
        raise QuantityError('La cantidad mínima es 0.001.')
    if not product.unit.decimals and base != base.to_integral_value():
        raise QuantityError(f'{product.name} solo admite unidades enteras.')
    return base


def add_stock(product, branch, quantity, *, presentation=None, capture_unit=None, user=None,
              reference='') -> Stock:
    """Suma una entrada a la sucursal y deja su movimiento en unidad base.

    `quantity` es lo capturado: en unidad base, en `capture_unit` (g, ml) o en piezas de
    `presentation`. Bloquea el stock para no pisar un cobro simultáneo.
    """
    base = _entry_base_quantity(product, presentation, quantity, capture_unit)
    with transaction.atomic():
        # Bloquear el producto impide que dos primeras entradas creen dos filas de stock;
        # no_key deja pasar a los cobros, que solo lo referencian.
        Product.objects.select_for_update(no_key=True).get(pk=product.pk)
        stock = Stock.objects.for_org(product.organization).select_for_update().filter(
            product=product, branch=branch,
        ).order_by('pk').first()
        if stock is None:
            # Se guarda ya con la entrada, en move_stock.
            stock = Stock(organization=product.organization, product=product, branch=branch)
        if stock.quantity + base > MAX_QUANTITY:
            raise QuantityError('El stock resultante es demasiado grande.')
        move_stock(stock, 'in', base, user=user, reference=reference)
    return stock


def move_stock(stock: Stock, movement_type: str, quantity: Decimal, *, user, reference: str):
    """Descuenta ('out') o suma (otro tipo) stock y deja su movimiento.

    `stock` debe estar bloqueado dentro de la transacción en curso.
    """
    before = stock.quantity
    stock.quantity = before - quantity if movement_type == 'out' else before + quantity
    stock.save()
    StockMovement.objects.create(
        organization=stock.organization,
        product=stock.product,
        stock=stock,
        type=movement_type,
        quantity=quantity,
        quantity_before=before,
        quantity_after=stock.quantity,
        reference=reference,
        created_by=user,
    )
