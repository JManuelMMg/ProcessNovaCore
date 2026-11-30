"""Operaciones de stock. Las cantidades van siempre en la unidad base del producto."""
from decimal import Decimal

from .models import Product, ProductPresentation, Stock, StockMovement
from .units import format_quantity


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
