"""Compras: lo que se pide, lo que llega, lo que se paga y lo que se anula."""
import json
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from urllib.parse import quote

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.finance.models import Expense
from apps.users.models import Organization

from .models import (Product, ProductPresentation, PurchaseOrder, PurchaseOrderItem, Stock)
from .services import StockError, add_stock, lock_stock, move_stock, read_quantity
from .units import MAX_QUANTITY, THOUSANDTH, QuantityError, format_quantity

CENT = Decimal('0.01')
MAX_MONEY = Decimal('9999999999.99')  # Lo que cabe en un campo de 12 dígitos con 2 decimales.
MAX_LINES = 100
MAX_ID = 2 ** 63 - 1


class PurchaseError(ValueError):
    """La compra no se puede hacer así; el mensaje se puede mostrar."""


@dataclass(frozen=True)
class Line:
    """Un renglón: `quantity` y `cost` son por presentación, o por unidad base si no hay."""

    product: Product
    presentation: ProductPresentation | None
    quantity: Decimal
    cost: Decimal
    new_price: Decimal | None = None

    @property
    def factor(self):
        return self.presentation.factor if self.presentation else Decimal('1')

    @property
    def total(self):
        return (self.quantity * self.cost).quantize(CENT, rounding=ROUND_HALF_UP)


def unit_cost(price, factor):
    """Costo por unidad base a partir de lo que costó la presentación."""
    return (price / factor).quantize(CENT, rounding=ROUND_HALF_UP)


def find(queryset, value):
    """El registro con ese id, o None si el id no es válido o no está en el queryset."""
    try:
        pk = int(str(value))
    except (TypeError, ValueError):
        return None
    return queryset.filter(pk=pk).first() if 0 < pk <= MAX_ID else None


def plain_number(raw):
    """Lo que se escribe en México: '$1,200.50' es mil doscientos; '2,5' es dos y medio."""
    text = str(raw if raw is not None else '').replace('$', '').strip()
    if re.fullmatch(r'[0-9]{1,3}(,[0-9]{3})+(\.[0-9]*)?', text):
        return text.replace(',', '')
    return text.replace(',', '.')


def _money(raw, name):
    try:
        value = Decimal(plain_number(raw))
    except (InvalidOperation, ValueError, RecursionError):
        raise PurchaseError(f'Escribe {name}.') from None
    # copy_abs no usa el contexto decimal: aguanta cualquier exponente.
    if not value.is_finite() or value.copy_abs() > MAX_MONEY:
        raise PurchaseError(f'Revisa {name}.')
    value = value.quantize(CENT, rounding=ROUND_HALF_UP)
    if value <= 0:
        raise PurchaseError(f'Revisa {name}: debe ser mayor que cero.')
    return value


def read_lines(organization, raw):
    """Lee los renglones que manda la pantalla: JSON con ids y lo escrito."""
    try:
        rows = json.loads(raw or '[]')
    except (ValueError, RecursionError):
        rows = None
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise PurchaseError('No se entendió la lista de productos.')
    if not rows:
        raise PurchaseError('Agrega al menos un producto.')
    if len(rows) > MAX_LINES:
        raise PurchaseError(f'Máximo {MAX_LINES} productos por compra.')
    return [_read_line(organization, row) for row in rows]


def _read_line(organization, row):
    product = find(Product.objects.for_org(organization).filter(type='product'),
                   row.get('product'))
    if product is None:
        raise PurchaseError('Un producto de la lista ya no existe.')
    presentation = None
    if row.get('presentation'):
        presentation = find(
            ProductPresentation.objects.for_org(organization).filter(product=product),
            row.get('presentation'))
        if presentation is None:
            raise PurchaseError(f'La presentación no es de {product.name}.')
    try:
        quantity = read_quantity(product, presentation, plain_number(row.get('quantity')))
    except QuantityError as error:
        raise PurchaseError(f'{product.name}: {error}') from None
    cost = _money(row.get('cost'), f'el costo de {product.name}')
    price = row.get('price')
    if price not in (None, ''):
        price = _money(price, f'el precio de {product.name}')
    else:
        price = None
    if quantity * cost > MAX_MONEY:
        raise PurchaseError(f'{product.name}: el importe es demasiado grande.')
    return Line(product, presentation, quantity, cost, price)


def _lock(organization):
    """Una compra a la vez por empresa: así no se repiten números ni envíos."""
    Organization.objects.select_for_update(no_key=True).get(pk=organization.pk)


def _next_number(organization):
    last = (PurchaseOrder.objects.for_org(organization).filter(number__regex=r'^C-[0-9]{5}$')
            .order_by('-number').values_list('number', flat=True).first())
    return f'C-{int(last[2:]) + 1 if last else 1:05d}'


def _locked(order):
    return (PurchaseOrder.objects.for_org(order.organization)
            .select_for_update().get(pk=order.pk))


def _add_item(order, line, **fields):
    base = line.quantity * line.factor
    if base > MAX_QUANTITY:
        raise PurchaseError(f'{line.product.name}: la cantidad es demasiado grande.')
    base = base.quantize(THOUSANDTH, rounding=ROUND_HALF_UP)
    return PurchaseOrderItem.objects.create(
        organization=order.organization, order=order, product=line.product,
        presentation=line.presentation, factor=line.factor, quantity=line.quantity,
        base_quantity=base, unit_price=line.cost, tax_rate=line.product.effective_tax_rate,
        **fields)


def _receive(order, line, user):
    """Mete un renglón al inventario y deja el costo (y el precio, si cambió) al día."""
    # Se vuelve a leer con bloqueo: el costo anterior debe ser el de este momento.
    product = Product.objects.select_for_update(no_key=True).get(pk=line.product.pk)
    try:
        add_stock(product, order.branch, line.quantity, presentation=line.presentation,
                  user=user, reference=f'Compra {order.number}')
    except QuantityError as error:
        raise PurchaseError(f'{product.name}: {error}') from None
    _add_item(order, line, received_quantity=line.quantity, previous_cost=product.cost)
    product.cost = unit_cost(line.cost, line.factor)
    if line.new_price is not None:
        product.price = line.new_price
    product.save(update_fields=['cost', 'price', 'updated_at'])


def _pay(order, user, on):
    order.paid_on = on
    if order.total > 0:
        order.expense = Expense.objects.create(
            organization=order.organization, category='merchandise', supplier=order.supplier,
            branch=order.branch, created_by=user, amount=order.total, tax_amount=order.tax,
            date=on, reference=order.number,
            description=f'Compra {order.number} · {order.supplier.name}')
    order.save(update_fields=['paid_on', 'expense', 'updated_at'])


def register_purchase(organization, *, supplier, branch, date, lines, paid, user, notes='',
                      client_key='', order=None):
    """Guarda una compra recibida. Con `order`, es ese pedido el que llega.

    Repetir la misma `client_key` devuelve la compra ya guardada sin sumar nada.
    """
    if date > timezone.localdate():
        raise PurchaseError('La fecha no puede ser futura.')
    if not lines:
        raise PurchaseError('Agrega al menos un producto.')
    if sum(line.total for line in lines) > MAX_MONEY:
        raise PurchaseError('La compra es demasiado grande.')
    with transaction.atomic():
        _lock(organization)
        if client_key:
            saved = PurchaseOrder.objects.for_org(organization).filter(
                client_key=client_key).first()
            if saved:
                return saved
        if order is None:
            purchase = PurchaseOrder(
                organization=organization, number=_next_number(organization), created_by=user)
        else:
            purchase = _locked(order)
            if purchase.status != 'sent':
                raise PurchaseError('Ese pedido ya se recibió o se canceló.')
            purchase.items.all().delete()
        purchase.supplier, purchase.branch, purchase.date = supplier, branch, date
        purchase.notes, purchase.client_key, purchase.status = notes, client_key, 'received'
        purchase.save()
        for line in lines:
            _receive(purchase, line, user)
        purchase.calculate_totals()
        if paid:
            _pay(purchase, user, date)
    return purchase


def pay_purchase(purchase, *, user, on):
    with transaction.atomic():
        purchase = _locked(purchase)
        if purchase.status != 'received' or purchase.cancelled_at:
            raise PurchaseError('Esa compra no se puede pagar.')
        if purchase.paid_on:
            raise PurchaseError('Ya estaba pagada.')
        _pay(purchase, user, on)


def void_purchase(purchase, *, user, reason):
    """Saca la mercancía, anula el gasto y regresa el costo. La compra queda a la vista."""
    reason = reason.strip()[:200]
    if not reason:
        raise PurchaseError('Escribe por qué se anula.')
    with transaction.atomic():
        purchase = _locked(purchase)
        if purchase.status != 'received':
            raise PurchaseError('Solo se anula una compra recibida.')
        if purchase.cancelled_at:
            raise PurchaseError('Ya estaba anulada.')
        items = list(purchase.items.select_related('product').order_by('pk'))
        needs = {}
        for item in items:
            needs[item.product] = needs.get(item.product, Decimal('0')) + item.base_quantity
        try:
            stocks = lock_stock(purchase.organization, purchase.branch, needs)
        except StockError as error:
            raise PurchaseError(
                f'Ya no se puede anular: de {error.product.name} quedan '
                f'{format_quantity(error.available)} y esta compra metió '
                f'{format_quantity(needs[error.product])}.') from None
        for product, quantity in needs.items():
            move_stock(stocks[product], 'out', quantity, user=user,
                       reference=f'Anulación {purchase.number}')
        cancelled = {'cancelled_at': timezone.now(), 'cancelled_by': user, 'cancel_reason': reason}
        _update(purchase, **cancelled)
        if purchase.expense:
            _update(purchase.expense, **cancelled)
        for product in needs:
            _restore_cost(product, purchase, [item for item in items if item.product == product])


def _update(instance, **values):
    # Con save y no update, para que quede en la bitácora.
    for name, value in values.items():
        setattr(instance, name, value)
    instance.save(update_fields=list(values))


def _restore_cost(product, purchase, items):
    """Si el costo sigue siendo el de la compra anulada, vuelve al de la anterior."""
    if product.cost != unit_cost(items[-1].unit_price, items[-1].factor):
        return
    latest = (PurchaseOrderItem.objects.for_org(purchase.organization)
              .filter(product=product, order__status='received',
                      order__cancelled_at__isnull=True)
              .order_by('-order__date', '-pk').first())
    product.cost = (unit_cost(latest.unit_price, latest.factor) if latest
                    else items[0].previous_cost)
    product.save(update_fields=['cost', 'updated_at'])


def create_order(organization, *, supplier, branch, lines, user):
    """Guarda un pedido pendiente: todavía no toca inventario ni dinero."""
    if not lines:
        raise PurchaseError('Pon al menos una cantidad.')
    if sum(line.total for line in lines) > MAX_MONEY:
        raise PurchaseError('El pedido es demasiado grande.')
    with transaction.atomic():
        _lock(organization)
        # Con el bloqueo puesto: dos toques seguidos no deben pedir dos veces lo mismo.
        if PurchaseOrderItem.objects.for_org(organization).filter(
                order__status='sent', order__branch=branch,
                product_id__in=[line.product.pk for line in lines]).exists():
            raise PurchaseError('Eso ya está pedido y va en camino.')
        order = PurchaseOrder.objects.create(
            organization=organization, number=_next_number(organization), supplier=supplier,
            branch=branch, status='sent', date=timezone.localdate(), created_by=user)
        for line in lines:
            _add_item(order, line)
        order.calculate_totals()
    return order


def cancel_order(order, *, user):
    with transaction.atomic():
        order = _locked(order)
        if order.status != 'sent':
            raise PurchaseError('Ese pedido ya se recibió o se canceló.')
        _update(order, status='cancelled', cancelled_at=timezone.now(), cancelled_by=user)


def reorder_groups(organization, branches):
    """Lo que está en su mínimo, por sucursal y por el último proveedor de cada producto.

    Lo que ya va en un pedido pendiente no se vuelve a sugerir.
    """
    low = list(Stock.objects.for_org(organization)
               .filter(branch__in=branches, quantity__lte=F('min_quantity'),
                       product__is_active=True, product__type='product')
               .select_related('product', 'branch').order_by('product__name', 'pk'))
    pending = set(PurchaseOrderItem.objects.for_org(organization)
                  .filter(order__status='sent', order__branch__in=branches)
                  .values_list('order__branch_id', 'product_id'))
    history = (PurchaseOrderItem.objects.for_org(organization)
               .filter(order__status='received', order__cancelled_at__isnull=True,
                       product_id__in=[stock.product_id for stock in low])
               .select_related('order__supplier', 'presentation')
               .order_by('-order__date', '-pk'))
    anywhere, here = {}, {}
    for item in history:
        anywhere.setdefault(item.product_id, item)
        here.setdefault((item.order.branch_id, item.product_id), item)

    groups, seen = {}, set()
    for stock in low:
        key = (stock.branch_id, stock.product_id)
        if key in pending or key in seen:
            continue
        seen.add(key)
        item = here.get(key) or anywhere.get(stock.product_id)
        supplier = item.order.supplier if item and item.order.supplier.is_active else None
        group = groups.setdefault(
            (stock.branch_id, supplier.pk if supplier else None),
            {'branch': stock.branch, 'supplier': supplier, 'rows': []})
        group['rows'].append({'stock': stock, 'product': stock.product, **_suggest(item)})
    return sorted(groups.values(), key=lambda group: (
        group['supplier'] is None, group['branch'].name,
        group['supplier'].name if group['supplier'] else ''))


def _suggest(item):
    """Lo mismo que la última compra; en unidad base si esa presentación ya no existe."""
    if item is None:
        return {'presentation': None, 'quantity': None, 'cost': None}
    presentation = item.presentation
    if presentation is not None and not presentation.is_active:
        presentation = None
    if presentation is not None or item.factor == 1:
        return {'presentation': presentation, 'quantity': item.quantity, 'cost': item.unit_price}
    return {'presentation': None, 'quantity': item.base_quantity,
            'cost': unit_cost(item.unit_price, item.factor)}


def item_terms(item):
    """(cantidad, presentación, costo) de un renglón.

    En unidad base si la presentación con que se compró ya se borró.
    """
    if item.presentation_id or item.factor == 1:
        return item.quantity, item.presentation, item.unit_price
    return item.base_quantity, None, unit_cost(item.unit_price, item.factor)


def order_message(order):
    lines = []
    for item in order.items.select_related('product', 'presentation').order_by('pk'):
        quantity, presentation, _ = item_terms(item)
        if presentation:
            lines.append(f'• {format_quantity(quantity)} × {presentation.name} de '
                         f'{item.product.name} '
                         f'({format_quantity(item.factor)} {item.product.base_unit})')
        else:
            lines.append(f'• {format_quantity(quantity)} {item.product.base_unit} de '
                         f'{item.product.name}')
    place = f'{order.organization.name} {order.branch.name if order.branch else ""}'.strip()
    return '\n'.join([f'Hola, le encargo para {place}:', *lines, 'Gracias.'])


def whatsapp_url(phone, text):
    """Abre WhatsApp con el mensaje escrito; sin número válido, deja elegir el contacto."""
    digits = re.sub(r'[^0-9]', '', phone or '')
    if len(digits) == 10:
        digits = f'52{digits}'  # México
    number = digits if 11 <= len(digits) <= 15 else ''
    return f'https://wa.me/{number}?text={quote(text, safe="")}'
