from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.views.decorators.http import require_POST, require_GET
from django.views.decorators.csrf import ensure_csrf_cookie
from django.db import transaction
from django.db.models import Prefetch, Q, Sum, Count, Avg
from django.utils.dateparse import parse_datetime
from django.utils import timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from datetime import timedelta, date
from functools import wraps
import json
import logging

from apps.billing.models import READONLY
from apps.users.ticket import offline_ticket_header, ticket_config
from core.permissions import has_permission, permission_required, tenant_required
from .cart import build_line, change_quantity, check_available, resolve_code, unit_price_for
from .models import Sale, SaleItem, SalesPayment
from .pricing import CENT, MAX_MONEY
from . import returns
from apps.inventory.models import Product, ProductPresentation, Stock
from apps.inventory.services import StockError, lock_stock, move_stock
from apps.inventory.units import (
    MAX_QUANTITY, THOUSANDTH, UNIT_CHOICES, QuantityError, format_quantity,
)
from apps.crm import credit, loyalty, services as crm
from apps.sales import register
from apps.crm.models import Customer
from apps.finance.models import Income
from apps.users.models import Organization

VALID_SALE_TYPES = {'pos', 'wholesale'}
PAYMENT_METHOD_ALIASES = {
    'card': 'card_debit',
    'debit': 'card_debit',
    'credit': 'card_credit',
}
MAX_ID = 2 ** 63 - 1
MAX_OFFLINE_ID_LENGTH = 100
# Primera línea de las notas de una venta sin conexión: identificador interno.
OFFLINE_PREFIX = 'offline:'

logger = logging.getLogger(__name__)


class CartError(Exception):
    """Petición que no se puede atender; el mensaje se muestra al usuario."""

    def __init__(self, message, status=400, **extra):
        super().__init__(message)
        self.status = status
        self.extra = extra


def _json_errors(view_func):
    """Responde los errores como JSON. Lo escrito en la transacción ya se habrá deshecho."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        try:
            return view_func(request, *args, **kwargs)
        except CartError as error:
            return JsonResponse({'error': str(error), **error.extra}, status=error.status)
        except StockError as error:
            return JsonResponse(
                {'error': str(error), 'available': float(error.available)}, status=400,
            )
        except (QuantityError, credit.CreditError) as error:
            return JsonResponse({'error': str(error)}, status=400)
    return wrapper


def _products_qs(request):
    return Product.objects.for_org(request.organization).filter(is_active=True)


def _sales_qs(request):
    qs = Sale.objects.for_org(request.organization).select_related('branch', 'created_by', 'customer')
    if request.user_role != 'admin_central' and request.branch:
        qs = qs.filter(branch=request.branch)
    return qs


def _get_stock(product, branch):
    if not branch:
        return Stock.objects.filter(product=product).first()
    return Stock.objects.filter(product=product, branch=branch).first()


def _read_json(request):
    try:
        data = json.loads(request.body)
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict):
        raise CartError('La petición no es válida.')
    return data


def _read_id(value, name):
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) < 20:
        value = int(value)
    if isinstance(value, int) and not isinstance(value, bool) and 0 < value <= MAX_ID:
        return value
    raise CartError(f'{name}: identificador no válido.')


def _read_number(value, message):
    """Número finito escrito como número o texto."""
    if isinstance(value, (int, float, str)) and not isinstance(value, bool):
        try:
            number = Decimal(str(value).strip().replace(',', '.'))
        except (InvalidOperation, ValueError):
            pass
        else:
            if number.is_finite():
                return number
    raise CartError(message)


def _read_delta(value):
    message = 'El cambio de cantidad no es válido.'
    delta = _read_number(value, message)
    if delta.copy_abs() > MAX_QUANTITY:  # abs() desborda con exponentes enormes.
        raise CartError(message)
    return delta.quantize(THOUSANDTH, rounding=ROUND_HALF_UP)


def _read_amount_paid(value):
    """Cero (o sin indicar) significa que se paga el total exacto."""
    if value is None or value == '':
        return Decimal('0')
    message = 'El monto pagado no es válido.'
    amount = _read_number(value, message)
    if not 0 <= amount <= MAX_MONEY:
        raise CartError(message)
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def _read_payment_method(value):
    if value is None or value == '':
        return 'cash'
    if isinstance(value, str):
        method = PAYMENT_METHOD_ALIASES.get(value, value)
        if method in dict(SalesPayment.PAYMENT_METHODS):
            return method
    raise CartError('Método de pago no válido.')


def _read_sale_type(value):
    if value is None or value == '':
        return 'pos'
    if isinstance(value, str) and value in VALID_SALE_TYPES:
        return value
    raise CartError('Tipo de venta no válido.')


def _read_new_customer(value):
    """El cliente nuevo que escribe el cajero: (nombre, celular). El celular puede faltar."""
    if not isinstance(value, dict):
        raise CartError('Los datos del cliente nuevo no son válidos.')
    name = value.get('name')
    name = ' '.join(name.split()) if isinstance(name, str) else ''
    if not name:
        raise CartError('Escribe el nombre del cliente nuevo.')
    if len(name) > 255:
        raise CartError('El nombre del cliente es demasiado largo.')
    phone = value.get('phone')
    phone = '' if phone is None else phone
    if not isinstance(phone, str) or (phone.strip() and not crm.phone_ok(phone)) or len(phone.strip()) > 20:
        raise CartError('El celular lleva de 10 a 15 dígitos, con lada.')
    return name, phone.strip()


def _read_customer(request, data):
    """(cliente elegido, datos del cliente nuevo): a lo más uno de los dos."""
    customer_id = data.get('customer_id')
    has_id = customer_id is not None and customer_id != ''
    if data.get('new_customer') is not None:
        if has_id:
            raise CartError('Elige un cliente o crea uno nuevo, no los dos.')
        return None, _read_new_customer(data['new_customer'])
    if not has_id:
        return None, None
    customer = Customer.objects.for_org(request.organization).filter(
        id=_read_id(customer_id, 'Cliente'),
    ).first()
    if not customer:
        raise CartError('Cliente no encontrado.')
    return customer, None


def _create_customer(organization, new_customer):
    name, phone = new_customer
    return (crm.find_by_phone(organization, phone) if phone else None) \
        or Customer.objects.create(organization=organization, name=name, phone=phone)


def _parse_money(value):
    """Importe de una venta ya cobrada: lo ilegible cuenta como cero en vez de rechazarla."""
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError, RecursionError):
        return Decimal('0')
    if not number.is_finite() or number.copy_abs() > MAX_MONEY:
        return Decimal('0')
    return number.quantize(CENT, rounding=ROUND_HALF_UP)


def _read_offline_id(value):
    """Identificador que puso la caja. Se guarda en la primera línea de las notas."""
    # Sin saltos de línea ni caracteres de control, esa línea identifica una sola venta.
    if (isinstance(value, str) and 0 < len(value) <= MAX_OFFLINE_ID_LENGTH
            and value.isprintable()):
        return value
    raise CartError('El identificador de la venta sin conexión no es válido.')


def _read_charged_total(value):
    """Total que cobró la caja sin conexión; None si la venta no lo indica."""
    if value is None or value == '':
        return None
    message = 'El total cobrado no es válido.'
    total = _read_number(value, message)
    if not 0 <= total <= MAX_MONEY:
        raise CartError(message)
    return total.quantize(CENT, rounding=ROUND_HALF_UP)


def _draft_sale(request, lock=False):
    """La venta en captura de esta sesión y organización: la única que el POS modifica."""
    sale_id = request.session.get('current_sale')
    if not sale_id:
        return None
    sales = Sale.objects.for_org(request.organization).filter(id=sale_id, status='draft')
    if lock:
        # Un cobro y un cambio simultáneos sobre la misma venta se hacen uno tras otro.
        sales = sales.select_for_update()
    return sales.first()


def _cart_item(sale, item_id):
    item = sale.items.select_related('product', 'presentation').filter(
        id=item_id,
    ).first() if sale else None
    if not item:
        raise CartError('La línea no está en la venta actual.', status=404)
    return item


def _base_needs(lines):
    """Total en unidad base por producto, sumando todas sus líneas."""
    needs = {}
    for line in lines:
        needs[line.product] = needs.get(line.product, 0) + line.base_quantity
    return needs


def _check_cart_stock(request, sale, line, replaced):
    """Comprueba que alcance para `line` junto con las demás líneas de su producto."""
    others = Decimal('0')
    if sale:
        items = sale.items.filter(product=line.product)
        if replaced:
            items = items.exclude(pk=replaced.pk)
        others = sum((item.base_quantity for item in items), others)
    try:
        lock_stock(request.organization, request.branch,
                   {line.product: others + line.base_quantity})
    except StockError as error:
        raise CartError(
            f'Stock insuficiente. Disponible: {format_quantity(error.available)}',
            available=float(error.available),
        ) from None


def _find_presentation(organization, product, presentation_id):
    """Presentación pedida (None si no se pide): activa y del mismo producto."""
    if presentation_id is None or presentation_id == '':
        return None
    presentation = ProductPresentation.objects.for_org(organization).filter(
        id=_read_id(presentation_id, 'Presentación'), product=product, is_active=True,
    ).first()
    if not presentation:
        raise CartError(f'La presentación de {product.name} no está disponible.')
    return presentation


def _apply_line(item, line):
    """Copia en una línea de venta lo calculado por build_line."""
    item.product = line.product
    item.presentation = line.presentation
    item.quantity = line.quantity
    item.unit_label = line.unit_label
    item.unit_factor = line.unit_factor
    item.unit_price = line.unit_price
    item.tax_rate = line.tax_rate
    item.requested_amount = line.requested_amount
    # El precio se acaba de tomar del catálogo, que ya incluye el impuesto.
    item.price_includes_tax = True


def _update_total(sale):
    if (sale.items.aggregate(Sum('total'))['total__sum'] or 0) > MAX_MONEY:
        raise CartError('El total de la venta es demasiado grande.')
    sale.calculate_total()


def _serialize_item(item):
    return {
        'id': item.id,
        'product_id': item.product_id,
        'presentation_id': item.presentation_id,
        'product_name': item.product.name,
        'quantity': float(item.quantity),
        'unit_label': item.unit_label,
        'allows_decimals': item.presentation_id is None and item.product.unit.decimals,
        'unit_price': float(item.unit_price),
        'subtotal': float(item.subtotal),
        'tax_amount': float(item.tax_amount),
        'total': float(item.total),
        'requested_amount': (
            None if item.requested_amount is None else float(item.requested_amount)
        ),
    }


def _serialize_cart(sale):
    items = sale.items.select_related('product').order_by('id')
    return {
        'items': [_serialize_item(item) for item in items],
        'subtotal': float(sale.subtotal),
        'tax': float(sale.tax),
        'total': float(sale.total),
    }


@login_required
@tenant_required
@permission_required('pos')
@ensure_csrf_cookie
def pos_view(request):
    presentations = ProductPresentation.objects.for_org(request.organization).filter(
        is_active=True,
    )
    products = _products_qs(request).select_related('category').prefetch_related(
        Prefetch('presentations', queryset=presentations, to_attr='active_presentations'),
    )
    from apps.inventory.models import Category
    categories = Category.objects.for_org(request.organization)
    branches = []
    if request.user_role == 'admin_central':
        from apps.users.models import Branch
        branches = Branch.objects.for_org(request.organization).filter(is_active=True)
    return render(request, 'sales/pos.html', {
        'products': products,
        'categories': categories,
        'branches': branches,
        'can_create_products': request.user_role in ('admin_central', 'branch_manager'),
        'unit_choices': UNIT_CHOICES,
        'ticket_header': offline_ticket_header(request.organization, request.branch, request.user),
    })


@login_required
@tenant_required
@permission_required('pos')
@require_POST
@_json_errors
def api_add_to_cart(request):
    data = _read_json(request)
    product_id = _read_id(data.get('product_id'), 'Producto')
    sale_type = _read_sale_type(data.get('sale_type'))
    product = _products_qs(request).filter(id=product_id).first()
    if not product:
        raise CartError('Producto no encontrado.', status=404)
    if not request.branch:
        raise CartError(
            'No hay una sucursal activa seleccionada. '
            'Por favor, selecciona una sucursal antes de agregar productos.'
        )
    presentation = _find_presentation(
        request.organization, product, data.get('presentation_id'),
    )
    line = build_line(
        product, presentation=presentation, quantity=data.get('quantity'),
        capture_unit=data.get('capture_unit'), amount=data.get('amount'), sale_type=sale_type,
    )

    with transaction.atomic():
        sale = _draft_sale(request, lock=True)
        existing = None
        # Cada venta por monto es una línea aparte.
        if sale and line.requested_amount is None:
            existing = sale.items.filter(
                product=product, presentation=presentation, requested_amount__isnull=True,
            ).order_by('id').first()
        if existing:
            line = build_line(
                product, presentation=presentation,
                quantity=existing.quantity + line.quantity, sale_type=sale_type,
            )
        _check_cart_stock(request, sale, line, replaced=existing)
        if not sale:
            sale = Sale.objects.create(
                organization=request.organization,
                branch=request.branch,
                created_by=request.user,
                status='draft',
            )
        item = existing or SaleItem(organization=request.organization, sale=sale)
        _apply_line(item, line)
        item.save()
        sale.type = sale_type
        _update_total(sale)
    # La venta solo se recuerda cuando ya quedó guardada.
    request.session['current_sale'] = sale.id
    return JsonResponse({'item': _serialize_item(item), 'cart': _serialize_cart(sale)})


@login_required
@tenant_required
@permission_required('pos')
@require_POST
@_json_errors
def api_update_item_quantity(request):
    """Cambia una línea con `delta` o fija su `quantity` (con `capture_unit` opcional)."""
    data = _read_json(request)
    item_id = _read_id(data.get('item_id'), 'Línea')
    by_delta = 'delta' in data
    if by_delta == ('quantity' in data) or (by_delta and 'capture_unit' in data):
        raise CartError('Indica la nueva cantidad o el cambio, solo uno.')
    delta = _read_delta(data['delta']) if by_delta else None
    if not request.branch:
        raise CartError('No hay una sucursal activa seleccionada.')

    with transaction.atomic():
        sale = _draft_sale(request, lock=True)
        item = _cart_item(sale, item_id)
        if by_delta and item.quantity + delta <= 0:
            item.delete()
            _update_total(sale)
        elif delta != 0:
            if by_delta:
                line = change_quantity(item, item.quantity + delta)
            else:
                line = change_quantity(item, data['quantity'], data.get('capture_unit'))
            # Sin cambio de cantidad no se toca: una línea por monto sigue siéndolo.
            if line.quantity != item.quantity:
                # Reducir siempre se permite, aunque el stock haya bajado.
                if line.base_quantity > item.base_quantity:
                    _check_cart_stock(request, sale, line, replaced=item)
                item.quantity = line.quantity
                item.requested_amount = None
                item.save()
                _update_total(sale)
    return JsonResponse({'success': True, 'cart': _serialize_cart(sale)})


@login_required
@tenant_required
@permission_required('pos')
@require_POST
@_json_errors
def api_remove_from_cart(request):
    item_id = _read_id(_read_json(request).get('item_id'), 'Línea')
    with transaction.atomic():
        sale = _draft_sale(request, lock=True)
        _cart_item(sale, item_id).delete()
        _update_total(sale)
    return JsonResponse({'success': True, 'cart': _serialize_cart(sale)})


@login_required
@tenant_required
@permission_required('pos')
@require_GET
def api_get_cart(request):
    sale = _draft_sale(request)
    if not sale:
        return JsonResponse({'items': [], 'total': 0.0})
    return JsonResponse(_serialize_cart(sale))


@login_required
@tenant_required
@permission_required('pos')
@require_POST
def api_clear_cart(request):
    with transaction.atomic():
        sale = _draft_sale(request, lock=True)
        if sale:
            sale.delete()
    request.session.pop('current_sale', None)
    return JsonResponse({'success': True})


@login_required
@tenant_required
@permission_required('pos')
@require_POST
@_json_errors
def api_checkout(request):
    data = _read_json(request)
    # Fiado: lo recibido es un abono inicial en efectivo y el resto queda a deber.
    fiado = data.get('payment_method') == 'fiado'
    payment_method = 'cash' if fiado else _read_payment_method(data.get('payment_method'))
    amount_paid = _read_amount_paid(data.get('amount_paid'))
    sale_type = _read_sale_type(data.get('sale_type'))
    customer, new_customer = _read_customer(request, data)
    if fiado and not customer and not new_customer:
        raise CartError('Para fiar, elige al cliente o anota uno nuevo.')

    with transaction.atomic():
        sale = _draft_sale(request, lock=True)
        if not sale:
            raise CartError('No hay venta activa')
        if not request.branch:
            raise CartError(
                'No hay una sucursal activa seleccionada. '
                'Por favor, selecciona una sucursal primero.'
            )
        items = list(sale.items.select_related('product', 'presentation').order_by('id'))
        if not items:
            raise CartError('No hay productos en la venta')
        for item in items:
            check_available(item.product, item.presentation)
        stocks = lock_stock(request.organization, request.branch, _base_needs(items))
        _update_total(sale)
        if fiado:
            if amount_paid >= sale.total:
                raise CartError('Con fiado, lo recibido es menor al total. Si paga todo, cobra en efectivo.')
        elif amount_paid <= 0:
            amount_paid = sale.total
        if not fiado and amount_paid < sale.total:
            raise CartError(f'Pago insuficiente. Faltan ${sale.total - amount_paid:.2f}')

        if new_customer:
            # Se crea con la venta: si algo falla antes, no queda un cliente suelto.
            customer = _create_customer(request.organization, new_customer)

        for item in items:
            move_stock(
                stocks[item.product], 'out', item.base_quantity,
                user=request.user, reference=f'Venta #{sale.id}',
            )

        change = max(Decimal('0'), amount_paid - sale.total)
        if fiado:
            customer = credit.lock(customer)
            sale.credit_amount = sale.total - amount_paid
            credit.check_limit(customer, sale.credit_amount)
        if amount_paid > 0:
            SalesPayment.objects.create(
                sale=sale,
                amount=amount_paid,
                method=payment_method,
                organization=request.organization,
            )
        sale.status = 'paid'
        sale.paid_amount = amount_paid
        sale.change_amount = change
        sale.type = sale_type
        if customer:
            sale.customer = customer
        sale.branch = request.branch
        sale.save()
        if fiado:
            credit.charge(sale, request.user)
    request.session.pop('current_sale', None)
    return JsonResponse({
        'success': True,
        'sale_id': sale.id,
        'sale_number': sale.number,
        'total': float(sale.total),
        'amount_paid': float(amount_paid),
        'change': float(change),
        'credit': float(sale.credit_amount),
        'customer_id': customer.pk if customer else None,
        'cart_cleared': True,
    })


@login_required
@tenant_required
@permission_required('pos')
@require_POST
@_json_errors
def api_scan_product(request):
    barcode = _read_json(request).get('barcode')
    if not isinstance(barcode, str) or not barcode.strip():
        raise CartError('Código vacío')
    barcode = barcode.strip()
    match = resolve_code(request.organization, barcode)
    if not match:
        return JsonResponse({'error': 'Producto no encontrado', 'barcode': barcode}, status=404)
    product, presentation = match
    stock = _get_stock(product, request.branch)
    return JsonResponse({
        'product': {
            'id': product.id,
            'presentation_id': presentation.id if presentation else None,
            'name': product.name,
            'price': float(product.sale_price),
            'sku': product.sku,
            'barcode': product.barcode,
            'stock': float(stock.quantity) if stock else 0,
            'retail_price': float(product.sale_price),
            'wholesale_price': float(unit_price_for(product, None, 'wholesale')),
        }
    })


@login_required
@tenant_required
@permission_required('pos')
@require_POST
@_json_errors
def api_switch_branch(request):
    if request.user_role != 'admin_central':
        return JsonResponse({'error': 'Sin permiso'}, status=403)
    branch_id = _read_id(_read_json(request).get('branch_id'), 'Sucursal')
    from apps.users.models import Branch
    branch = Branch.objects.filter(
        id=branch_id, organization=request.organization, is_active=True
    ).first()
    if not branch:
        return JsonResponse({'error': 'Sucursal no encontrada'}, status=404)
    request.session['active_branch_id'] = branch.id
    request.session.pop('current_sale', None)
    return JsonResponse({'success': True, 'branch_name': branch.name})


@login_required
@tenant_required
@permission_required('pos')
@require_GET
def api_products_cache(request):
    presentations = ProductPresentation.objects.for_org(request.organization).filter(
        is_active=True,
    )
    product_list = list(
        _products_qs(request).select_related('category')
        .prefetch_related(Prefetch('presentations', queryset=presentations))
    )
    stock_map = {}
    if request.branch:
        stock_rows = Stock.objects.filter(
            organization=request.organization,
            branch=request.branch,
            product_id__in=[p.id for p in product_list],
        ).values_list('product_id', 'quantity')
        stock_map = dict(stock_rows)

    products = []
    for p in product_list:
        products.append({
            'id': p.id,
            'name': p.name,
            'sku': p.sku,
            'barcode': p.barcode or '',
            'price': float(p.sale_price),
            'category_id': p.category_id,
            'stock': float(stock_map.get(p.id, 0)),
            'tax_rate': float(p.tax_rate),
            'is_taxable': p.is_taxable,
            'base_unit': p.base_unit,
            'allows_decimals': p.unit.decimals,
            'wholesale_price': float(unit_price_for(p, None, 'wholesale')),
            'presentations': [{
                'id': presentation.id,
                'name': presentation.name,
                'factor': float(presentation.factor),
                'barcode': presentation.barcode,
                'price': float(unit_price_for(p, presentation, 'pos')),
                'wholesale_price': float(unit_price_for(p, presentation, 'wholesale')),
            } for presentation in p.presentations.all()],
        })
    return JsonResponse({
        'products': products,
        'branch_id': request.branch.id if request.branch else None,
        'branch_name': request.branch.name if request.branch else None,
        'cached_at': timezone.now().isoformat(),
    })


def _find_offline_sale(organization, marker):
    """Venta ya registrada con ese identificador, tenga o no más notas."""
    candidates = Sale.objects.for_org(organization).filter(
        # Las notas guardadas desde el admin separan las líneas con \r\n.
        Q(notes=marker) | Q(notes__startswith=marker + '\n')
        | Q(notes__startswith=marker + '\r'),
    ).order_by('pk')
    # SQLite no distingue mayúsculas al comparar prefijos: se confirma la primera línea.
    return next((sale for sale in candidates if sale.notes.splitlines()[0] == marker), None)


def _read_offline_line(request, item_data, default_sale_type):
    """Línea de la cola: {product_id, presentation_id?, quantity, amount?, sale_type?}."""
    # Cada línea lleva el tipo de precio con que se cobró; la cola anterior, solo la venta.
    sale_type = item_data.get('sale_type')
    if sale_type is None or sale_type == '':
        sale_type = default_sale_type
    else:
        sale_type = _read_sale_type(sale_type)
    product_id = _read_id(item_data.get('product_id'), 'Producto')
    product = _products_qs(request).filter(id=product_id).first()
    if not product:
        raise CartError('Producto no encontrado o ya no disponible.')
    presentation = _find_presentation(
        request.organization, product, item_data.get('presentation_id'),
    )
    quantity = item_data.get('quantity')
    amount = item_data.get('amount')
    try:
        if amount is not None:
            # Se respeta lo cobrado: la cantidad sale del precio actual.
            quantity = None
        elif quantity is None:
            raise QuantityError('Falta la cantidad.')
        return build_line(
            product, presentation=presentation, quantity=quantity, amount=amount,
            sale_type=sale_type,
        )
    except QuantityError as error:
        raise CartError(f'{product.name}: {error}') from None


def _check_offline_branch(request, branch_id):
    """La caja anota la sucursal donde cobró: la venta no se registra en otra.

    Sin sucursal anotada (ventas guardadas por la caja anterior) se registra en la activa.
    """
    if branch_id is None:
        return
    if _read_id(branch_id, 'Sucursal') != request.branch.id:
        raise CartError(
            'Esta venta se guardó para otra sucursal. '
            'Cambia a esa sucursal para enviarla.'
        )


def _check_offline_date(request, created_at):
    """En solo lectura se reciben las ventas hechas antes del corte, no las posteriores."""
    subscription = request.subscription
    if request.user.is_superuser or not subscription or subscription.status() != READONLY:
        return
    try:
        sold = parse_datetime(str(created_at))
    except ValueError:
        sold = None
    if not sold or not subscription.cutoff() or timezone.localdate(sold) > subscription.cutoff():
        raise CartError('Esta venta se hizo cuando la cuenta ya estaba en solo lectura. '
                        'Renueva tu plan para registrarla.')


def _sync_offline_sale(request, sale_data):
    """Registra una venta hecha sin conexión. Debe llamarse dentro de una transacción."""
    marker = f'{OFFLINE_PREFIX}{_read_offline_id(sale_data.get("offline_id"))}'
    # Bloquea la organización para que dos reintentos simultáneos no dupliquen la venta.
    # no_key deja pasar a los cobros, que solo la referencian: con el otro bloqueo
    # PostgreSQL podría trabar ambas transacciones entre sí.
    Organization.objects.select_for_update(no_key=True).get(pk=request.organization.pk)
    existing = _find_offline_sale(request.organization, marker)
    if existing:
        return existing

    _check_offline_date(request, sale_data.get('created_at'))
    if not request.branch:
        raise CartError('No hay una sucursal activa seleccionada')
    _check_offline_branch(request, sale_data.get('branch_id'))
    items = sale_data.get('items')
    if not items:
        raise CartError('No hay productos en la venta')
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise CartError('Los productos de la venta no son válidos')

    sale_type = _read_sale_type(sale_data.get('sale_type'))
    payment_method = _read_payment_method(sale_data.get('payment_method'))
    charged_total = _read_charged_total(sale_data.get('charged_total'))
    lines = [_read_offline_line(request, item_data, sale_type) for item_data in items]
    stocks = lock_stock(request.organization, request.branch, _base_needs(lines))

    # Se crea en borrador: al pasar a "pagada" ya debe tener su total.
    sale = Sale.objects.create(
        organization=request.organization,
        branch=request.branch,
        created_by=request.user,
        status='draft',
        type=sale_type,
        notes=marker,
    )
    for line in lines:
        item = SaleItem(organization=request.organization, sale=sale)
        _apply_line(item, line)
        item.save()
        move_stock(
            stocks[line.product], 'out', item.base_quantity,
            user=request.user, reference=f'Venta offline #{sale.id}',
        )
    _update_total(sale)

    total = sale.total.quantize(CENT, rounding=ROUND_HALF_UP)
    if charged_total is not None and charged_total != total:
        sale.notes += (
            f'\nDiferencia: en caja se cobró ${charged_total:.2f} '
            f'y la venta se registró por ${total:.2f}.'
        )
    amount_paid = _parse_money(sale_data.get('amount_paid'))
    if amount_paid <= 0:
        # Sin monto indicado se pagó exacto lo que mostró la caja.
        amount_paid = total if charged_total is None else charged_total
    SalesPayment.objects.create(
        sale=sale,
        amount=amount_paid,
        method=payment_method,
        organization=request.organization,
    )
    sale.paid_amount = amount_paid
    sale.change_amount = max(Decimal('0'), _parse_money(sale_data.get('change')))
    # La venta ya se cobró: un cliente que no se pueda poner no debe perderla.
    try:
        customer, new_customer = _read_customer(request, sale_data)
        if new_customer:
            customer = _create_customer(request.organization, new_customer)
        sale.customer = customer
    except CartError as error:
        sale.notes += f'\nCliente no registrado: {error}'
    sale.status = 'paid'
    sale.save()
    return sale


@login_required
@tenant_required
@permission_required('pos')
@require_POST
@_json_errors
def api_sync_offline(request):
    sales = _read_json(request).get('sales')
    if not isinstance(sales, list) or not all(isinstance(sale, dict) for sale in sales):
        raise CartError('Las ventas enviadas no son válidas.')
    results = []

    for sale_data in sales:
        offline_id = sale_data.get('offline_id')
        # Solo se devuelve si es texto: un NaN dejaría la respuesta ilegible.
        result = {'offline_id': offline_id if isinstance(offline_id, str) else None}
        try:
            # Una transacción por venta: si falla, no queda nada a medias.
            with transaction.atomic():
                sale = _sync_offline_sale(request, sale_data)
            result.update(sale_id=sale.id, success=True)
        except (CartError, StockError, QuantityError) as error:
            result.update(success=False, error=str(error))
        except Exception:
            logger.exception('No se pudo sincronizar una venta sin conexión')
            result.update(
                success=False, error='No se pudo registrar la venta. Inténtalo de nuevo.',
            )
        results.append(result)

    return JsonResponse({'results': results})


@login_required
@tenant_required
@permission_required('sales_history')
def sale_list(request):
    from django.core.paginator import Paginator
    from datetime import date

    # Las canceladas no cuentan como venta, pero se pueden consultar con su filtro.
    status = 'cancelled' if request.GET.get('status') == 'cancelled' else 'paid'
    sales = _sales_qs(request).filter(status=status).select_related('branch', 'created_by')

    # Date filters
    date_from = request.GET.get('from')
    date_to = request.GET.get('to')
    if date_from:
        try:
            from_dt = date.fromisoformat(date_from)
            sales = sales.filter(created_at__date__gte=from_dt)
        except ValueError:
            pass
    if date_to:
        try:
            to_dt = date.fromisoformat(date_to)
            sales = sales.filter(created_at__date__lte=to_dt)
        except ValueError:
            pass

    # Export CSV
    if request.GET.get('export') == 'csv':
        import csv
        from django.http import HttpResponse
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = 'attachment; filename="ventas.csv"'
        response.write('\ufeff')  # BOM for Excel
        writer = csv.writer(response)
        writer.writerow(['#', 'Fecha', 'Cliente', 'Sucursal', 'Total', 'Método pago', 'Cajero'])
        for s in sales.select_related('customer', 'branch', 'created_by'):
            payment = s.payments.first()
            writer.writerow([
                s.number,
                s.created_at.strftime('%d/%m/%Y %H:%M'),
                s.customer.name if s.customer else '—',
                s.branch.name if s.branch else '—',
                float(s.total),
                payment.get_method_display() if payment else '—',
                s.created_by.get_full_name() or s.created_by.username if s.created_by else '—',
            ])
        return response

    paginator = Paginator(sales, 25)
    page_number = request.GET.get('page', 1)
    page_obj = paginator.get_page(page_number)

    return render(request, 'sales/sale_list.html', {
        'sales': page_obj,
        'page_obj': page_obj,
        'date_from': date_from or '',
        'date_to': date_to or '',
        'status': status,
        'page_query': _without_page(request.GET),
    })


def _without_page(params):
    """Los filtros de la lista tal como van en un enlace, sin el número de página."""
    params = params.copy()
    params.pop('page', None)
    return params.urlencode()


def _visible_notes(notes):
    """Notas de una venta sin el identificador interno de la venta sin conexión."""
    lines = notes.splitlines()
    if lines and lines[0].startswith(OFFLINE_PREFIX):
        del lines[0]
    return '\n'.join(lines).strip()


@login_required
@tenant_required
@permission_required('sales_history')
def sale_detail(request, pk):
    sale = get_object_or_404(_sales_qs(request), pk=pk)
    items = sale.items.select_related('product').all()
    payments = sale.payments.all()
    refunds = sale.refunds.all()
    can_cancel = request.user_role == 'admin_central' and sale.status == 'paid'
    return render(request, 'sales/sale_detail.html', {
        'sale': sale,
        'items': items,
        'payments': payments,
        'refunds': refunds,
        'can_cancel': can_cancel,
        'can_return': request.user_role in ('admin_central', 'branch_manager') and returns.can_return(sale),
        'sale_notes': _visible_notes(sale.notes),
    })


@login_required
@tenant_required
@permission_required('pos')
def sale_ticket(request, pk):
    """El ticket, para imprimir al cobrar y para reimprimir. Sin historial, solo las ventas propias."""
    sales = _sales_qs(request).exclude(status__in=['draft', 'pending'])
    if not has_permission(request.user, 'sales_history'):
        sales = sales.filter(created_by=request.user)
    sale = get_object_or_404(sales, pk=pk)
    return render(request, 'sales/ticket.html', {
        'sale': sale,
        'organization': request.organization,
        'cfg': ticket_config(request.organization),
        'items': sale.items.select_related('product').order_by('id'),
        'payments': sale.payments.all(),
        'auto_print': request.GET.get('print') == '1',
    })


@login_required
@tenant_required
@permission_required('users_manage')
@transaction.atomic
def sale_cancel(request, pk):
    """Cancel a paid sale (admin only)."""
    if request.method != 'POST':
        return redirect('sales:sale_detail', pk=pk)
    sale = get_object_or_404(
        Sale.objects.for_org(request.organization).select_for_update().filter(status='paid'),
        pk=pk,
    )
    # Revert stock
    for item in sale.items.select_related('product').order_by('product_id', 'id'):
        # Al surtir un pedido solo los productos físicos descuentan stock.
        if sale.order_id and item.product.type != 'product':
            continue
        stocks = Stock.objects.for_org(request.organization).select_for_update().filter(
            product=item.product,
        )
        if sale.branch:
            stocks = stocks.filter(branch=sale.branch)
        stock = stocks.order_by('pk').first()
        if stock:
            move_stock(
                stock, 'return',
                item.base_quantity - (item.returned_quantity * item.unit_factor).quantize(Decimal('0.001')),
                user=request.user, reference=f'Cancelación venta #{sale.number}',
            )
    sale.status = 'cancelled'
    sale.save()
    loyalty.adjust_for_return(sale, sale.refunds.aggregate(Sum('amount'))['amount__sum'] or 0, sale.total)
    register.record_cancel(sale, request.user)
    credit.cancel_sale(sale, request.user)
    # Contraasiento: el ingreso original se conserva para auditoría.
    recorded = sale.incomes.aggregate(Sum('amount'))['amount__sum']
    if recorded:
        Income.objects.create(
            organization=request.organization,
            sale=sale,
            customer=sale.customer,
            branch=sale.branch,
            created_by=request.user,
            type='refund',
            amount=-recorded,
            description=f'Cancelación de venta {sale.number}',
            date=timezone.localdate(),
            reference=sale.number,
        )
    if sale.customer:
        sale.customer.calculate_lifetime_value()
    messages.success(request, f'Venta {sale.number} cancelada y stock revertido.')
    return redirect('sales:sale_list')


@login_required
@tenant_required
@permission_required('sales_history')
def sales_analytics(request):
    """Sales analytics dashboard view."""
    today = timezone.localdate()
    start_week = today - timedelta(days=7)
    start_month = today - timedelta(days=30)

    sales_qs = _sales_qs(request).filter(status='paid')
    sales_today = sales_qs.filter(created_at__date=today)
    sales_week = sales_qs.filter(created_at__date__gte=start_week)
    sales_month = sales_qs.filter(created_at__date__gte=start_month)

    # Calculate totals
    total_today = sales_today.aggregate(Sum('total'))['total__sum'] or 0
    total_week = sales_week.aggregate(Sum('total'))['total__sum'] or 0
    total_month = sales_month.aggregate(Sum('total'))['total__sum'] or 0
    count_today = sales_today.count()
    count_week = sales_week.count()
    count_month = sales_month.count()
    avg_order_value = sales_month.aggregate(Avg('total'))['total__avg'] or 0

    # Top products by quantity sold
    top_products = SaleItem.objects.filter(
        organization=request.organization,
        sale__in=sales_month
    ).values('product__id', 'product__name', 'product__base_unit').annotate(
        total_quantity=Sum('base_quantity'),
        total_revenue=Sum('total')
    ).order_by('-total_quantity')[:10]

    # Daily sales for chart (last 30 days)
    daily_sales = []
    for i in range(30):
        day_date = today - timedelta(days=29 - i)
        day_total = sales_qs.filter(created_at__date=day_date).aggregate(Sum('total'))['total__sum'] or 0
        daily_sales.append({
            'date': day_date,
            'total': float(day_total)
        })

    # Sales by branch
    from apps.users.models import Branch
    sales_by_branch = []
    for branch in Branch.objects.for_org(request.organization).filter(is_active=True):
        branch_total = sales_qs.filter(branch=branch).aggregate(Sum('total'))['total__sum'] or 0
        sales_by_branch.append({
            'branch_name': branch.name,
            'total': float(branch_total)
        })

    context = {
        'total_today': float(total_today),
        'total_week': float(total_week),
        'total_month': float(total_month),
        'count_today': count_today,
        'count_week': count_week,
        'count_month': count_month,
        'avg_order_value': float(avg_order_value),
        'top_products': list(top_products),
        'daily_sales': daily_sales,
        'sales_by_branch': sales_by_branch
    }
    return render(request, 'sales/analytics.html', context)


@login_required
@tenant_required
@permission_required('sales_history')
@require_GET
def api_sales_stats(request):
    """API endpoint for sales statistics."""
    today = timezone.localdate()
    start_week = today - timedelta(days=7)
    start_month = today - timedelta(days=30)

    sales_qs = _sales_qs(request).filter(status='paid')
    sales_today = sales_qs.filter(created_at__date=today)
    sales_week = sales_qs.filter(created_at__date__gte=start_week)
    sales_month = sales_qs.filter(created_at__date__gte=start_month)

    # Calculate totals
    total_today = sales_today.aggregate(Sum('total'))['total__sum'] or 0
    total_week = sales_week.aggregate(Sum('total'))['total__sum'] or 0
    total_month = sales_month.aggregate(Sum('total'))['total__sum'] or 0
    count_today = sales_today.count()
    count_week = sales_week.count()
    count_month = sales_month.count()
    avg_order_value = sales_month.aggregate(Avg('total'))['total__avg'] or 0

    # Top products by quantity sold
    top_products = SaleItem.objects.filter(
        organization=request.organization,
        sale__in=sales_month
    ).values('product__id', 'product__name', 'product__base_unit').annotate(
        total_quantity=Sum('base_quantity'),
        total_revenue=Sum('total')
    ).order_by('-total_quantity')[:10]

    # Daily sales for chart (last 30 days)
    daily_sales = []
    for i in range(30):
        day_date = today - timedelta(days=29 - i)
        day_total = sales_qs.filter(created_at__date=day_date).aggregate(Sum('total'))['total__sum'] or 0
        daily_sales.append({
            'date': day_date.isoformat(),
            'total': float(day_total)
        })

    return JsonResponse({
        'total_today': float(total_today),
        'total_week': float(total_week),
        'total_month': float(total_month),
        'count_today': count_today,
        'count_week': count_week,
        'count_month': count_month,
        'avg_order_value': float(avg_order_value),
        'top_products': [
            {**row, 'total_quantity': float(row['total_quantity'])} for row in top_products
        ],
        'daily_sales': daily_sales
    })


@login_required
@tenant_required
@permission_required('sales_history')
@require_POST
def sale_return(request, pk):
    with transaction.atomic():
        sale = get_object_or_404(_sales_qs(request).select_for_update(of=('self',)), pk=pk)
        wanted = {int(key[4:]): value for key, value in request.POST.items()
                  if key.startswith('qty_') and key[4:].isdecimal()}
        method = request.POST.get('method')
        if method not in ('cash', 'card_debit', 'card_credit', 'transfer'):
            method = 'cash'
        reason = ' '.join(request.POST.get('reason', '').split())[:300] or 'Devolución'
        try:
            with transaction.atomic():
                refund = returns.give_back(sale, wanted, method=method, reason=reason, user=request.user)
        except returns.ReturnError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, f'Devolución registrada por ${refund.amount:,.2f}.')
    return redirect('sales:sale_detail', pk=pk)


@login_required
@tenant_required
@permission_required('pos')
@require_GET
def quote(request):
    """La cotización del carrito actual, para imprimir o mandar. No aparta mercancía."""
    sale = _draft_sale(request)
    items = list(sale.items.select_related('product').order_by('id')) if sale else []
    if not items:
        messages.error(request, 'Agrega productos a la caja para cotizarlos.')
        return redirect('sales:pos')
    return render(request, 'sales/quote.html', {
        'sale': sale, 'items': items, 'organization': request.organization,
        'branch': request.branch, 'today': timezone.localdate(),
        'valid_until': timezone.localdate() + timedelta(days=7),
    })
