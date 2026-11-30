"""Operaciones de stock. Las cantidades van siempre en la unidad base del producto."""
from decimal import Decimal

from .models import Product, Stock, StockMovement
from .units import format_quantity


class StockError(ValueError):
    """No hay stock suficiente; el mensaje se puede mostrar al usuario."""

    def __init__(self, product: Product, available: Decimal):
        self.product = product
        self.available = available
        super().__init__(
            f'Stock insuficiente para {product.name}. Disponible: {format_quantity(available)}'
        )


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
