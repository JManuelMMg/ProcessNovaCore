"""Pantallas de Compras: la lista, la captura, pagar y anular.

El administrador ve todas las sucursales; el encargado, solo la suya. El empleado no entra.
"""
import json
import uuid
from decimal import InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.finance.scope import Period, month_after
from apps.finance.templatetags.money import money
from apps.users.models import Branch
from core.permissions import permission_required, tenant_required

from .models import Product, PurchaseOrder, Supplier
from .purchase_forms import NEW_SUPPLIER, PurchaseForm, SupplierForm
from .purchasing import (MAX_LINES, Line, PurchaseError, cancel_order, create_order, find,
                         item_terms, order_message, pay_purchase, plain_number, read_lines,
                         register_purchase, reorder_groups, void_purchase, whatsapp_url)
from .services import read_quantity
from .units import QuantityError, format_quantity
from .views import _intake_data

LINE_KEYS = ('product', 'presentation', 'quantity', 'cost', 'price')


def _purchases_view(view):
    return login_required(tenant_required(permission_required('purchases')(view)))


def _own(period):
    """Las compras y pedidos que este usuario puede tocar."""
    queryset = PurchaseOrder.objects.for_org(period.organization)
    return queryset.filter(branch=period.branch) if period.restricted else queryset


def _branches(period):
    if period.one_branch:
        return [period.branch] if period.branch else []
    return period.branches


def _context(period, tab, groups=None, **extra):
    """Lo que usa el encabezado de Compras, con la cuenta de productos por pedir."""
    if groups is None:
        groups = reorder_groups(period.organization, _branches(period))
    return {'period': period, 'tab': tab, 'groups': groups,
            'reorder_count': sum(len(group['rows']) for group in groups), **extra}


def _supplier_phone(supplier):
    return supplier.mobile or supplier.contact_phone or supplier.phone


def _list_url(period, month=None):
    return f'{reverse("purchases:list")}?{period.query(month)}'


def _summary(purchase):
    """Qué se compró, en un renglón: «5 × Caja de Huevo» o «Huevo, Queso y 2 más»."""
    items = sorted(purchase.items.all(), key=lambda item: item.pk)
    if len(items) == 1:
        quantity, presentation, _ = item_terms(items[0])
        unit = f'× {presentation.name} de' if presentation else f'{items[0].product.base_unit} de'
        return f'{format_quantity(quantity)} {unit} {items[0].product.name}'
    names = [item.product.name for item in items]
    if len(names) > 3:
        names = [*names[:2], f'{len(names) - 2} más']
    return ' y '.join(filter(None, [', '.join(names[:-1]), *names[-1:]]))


@_purchases_view
def purchase_list(request):
    """Las compras del mes y, en el mes actual, también las que se siguen debiendo."""
    period = Period.from_request(request)
    received = PurchaseOrder.objects.for_org(period.organization).filter(status='received')
    if period.one_branch:
        received = received.filter(branch=period.branch)
    in_month = Q(date__gte=period.month, date__lt=month_after(period.month))
    valid = Q(cancelled_at__isnull=True)
    unpaid = valid & Q(paid_on__isnull=True)
    shown = in_month
    if period.month == period.today.replace(day=1):
        shown |= unpaid
    purchases = (received.filter(shown).select_related('supplier', 'branch', 'cancelled_by')
                 .prefetch_related('items__product', 'items__presentation')
                 .order_by('-date', '-pk'))
    bought = received.filter(in_month & valid).aggregate(total=Sum('total'), count=Count('pk'))
    owed = received.filter(unpaid).aggregate(total=Sum('total'), count=Count('pk'))
    return render(request, 'purchases/purchase_list.html', _context(
        period, 'list', base_url=reverse('purchases:list'),
        rows=[{'purchase': purchase, 'summary': _summary(purchase)} for purchase in purchases],
        bought=bought['total'] or 0, bought_count=bought['count'],
        owed=owed['total'] or 0, owed_count=owed['count']))


def _capture_products(organization, used=()):
    """Lo que la captura necesita de cada producto; `used` entra aunque esté inactivo."""
    products = (Product.objects.for_org(organization)
                .filter(Q(is_active=True) | Q(pk__in=used), type='product')
                .prefetch_related('presentations').order_by('name'))
    data = []
    for product in products:
        item = _intake_data(product)
        item['unit_label'] = product.unit.label.lower()
        item['cost'] = '' if product.cost is None else str(product.cost)
        item['price'] = str(product.price)
        for entry, presentation in zip(item['presentations'], product.presentations.all()):
            entry['active'] = presentation.is_active
        data.append(item)
    return data


def _order_lines(order):
    lines = []
    for item in order.items.select_related('presentation').order_by('pk'):
        quantity, presentation, cost = item_terms(item)
        lines.append({
            'product': str(item.product_id),
            'presentation': str(presentation.pk) if presentation else '',
            'quantity': format_quantity(quantity), 'cost': str(cost), 'price': ''})
    return lines


def _typed_lines(raw):
    """Lo que se había escrito, para volver a pintarlo si algo se rechazó."""
    try:
        rows = json.loads(raw or '[]')
    except (ValueError, RecursionError):
        return []
    if not isinstance(rows, list):
        return []
    return [{key: str(row.get(key, ''))[:40] for key in LINE_KEYS}
            for row in rows[:MAX_LINES] if isinstance(row, dict)]


def _supplier(organization, data):
    suppliers = Supplier.objects.for_org(organization)
    if data['supplier'] != NEW_SUPPLIER:
        return suppliers.get(pk=data['supplier'])
    name = data['new_supplier']
    existing = suppliers.filter(is_active=True, name__iexact=name).first()
    return existing or Supplier.objects.create(organization=organization, name=name)


@_purchases_view
def purchase_new(request):
    """Registrar una compra, o recibir un pedido (?pedido=ID)."""
    period = Period.from_request(request)
    organization = period.organization
    posted = request.method == 'POST'
    order_id = (request.POST.get('order') if posted else request.GET.get('pedido')) or ''
    order = find(_own(period).filter(status='sent').select_related('supplier'), order_id)

    if posted:
        key = request.POST.get('client_key', '')[:36]
        if key and PurchaseOrder.objects.for_org(organization).filter(client_key=key).exists():
            messages.info(request, 'Esa compra ya estaba guardada; no se anotó dos veces.')
            return redirect(_list_url(period))
    elif order_id and order is None:
        messages.error(request, 'Ese pedido ya se recibió o se canceló.')
        return redirect(_list_url(period))

    suppliers = Supplier.objects.for_org(organization).filter(
        Q(is_active=True) | Q(pk=order.supplier_id if order else None)).order_by('name')
    branches = (Branch.objects.for_org(organization).filter(is_active=True)
                .order_by('-is_main', 'name'))
    initial = {
        'date': period.today, 'paid': 'yes', 'client_key': uuid.uuid4().hex,
        'branch': (order.branch if order else period.branch or request.branch),
        'supplier': order.supplier_id if order else None,
    }
    form = PurchaseForm(
        request.POST if posted else None, initial=initial, suppliers=suppliers,
        branches=branches, restricted=period.restricted, today=period.today)

    if posted:
        valid = form.is_valid()
        if order_id and order is None:
            form.add_error(None, 'Ese pedido ya se recibió o se canceló.')
            valid = False
        if period.restricted and period.branch is None:
            form.add_error(None, 'Tu cuenta no tiene sucursal asignada.')
            valid = False
        if valid:
            data = form.cleaned_data
            try:
                lines = read_lines(organization, data['lines'])
                with transaction.atomic():
                    purchase = register_purchase(
                        organization, supplier=_supplier(organization, data),
                        branch=period.branch if period.restricted else data['branch'],
                        date=data['date'], lines=lines, paid=data['paid'] == 'yes',
                        user=request.user, notes=data['notes'],
                        client_key=data['client_key'], order=order)
            except PurchaseError as error:
                form.add_error(None, str(error))
            else:
                after = (f'Se anotó un gasto de {money(purchase.total)} en Finanzas.'
                         if purchase.paid_on else
                         f'Quedas debiendo {money(purchase.total)} a {purchase.supplier.name}.')
                messages.success(request, f'Compra {purchase.number} guardada. {after}')
                if not period.restricted and period.branch:
                    period.branch = purchase.branch  # que lo recién guardado quede a la vista
                return redirect(_list_url(period, purchase.date.replace(day=1)))

    if posted:
        lines = _typed_lines(request.POST.get('lines'))
    else:
        lines = _order_lines(order) if order else []
    used = [int(line['product']) for line in lines if line['product'].isdecimal()
            and len(line['product']) < 19]
    return render(request, 'purchases/purchase_form.html', {
        'period': period, 'form': form, 'order': order, 'order_id': order_id, 'lines': lines,
        'products': _capture_products(organization, used), 'list_url': _list_url(period)})


@_purchases_view
@require_POST
def purchase_pay(request, pk):
    period = Period.from_request(request)
    purchase = get_object_or_404(_own(period).filter(status='received'), pk=pk)
    try:
        pay_purchase(purchase, user=request.user, on=period.today)
    except PurchaseError as error:
        messages.error(request, str(error))
    else:
        messages.success(
            request, f'Anotado: hoy salió un gasto de {money(purchase.total)} en Finanzas.')
    return redirect(_list_url(period))


@_purchases_view
@require_POST
def purchase_void(request, pk):
    period = Period.from_request(request)
    purchase = get_object_or_404(_own(period).filter(status='received'), pk=pk)
    try:
        void_purchase(purchase, user=request.user, reason=request.POST.get('reason', ''))
    except PurchaseError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, 'Compra anulada. La mercancía salió del inventario.')
    return redirect(_list_url(period))


@_purchases_view
def supplier_list(request, pk=None):
    """Los proveedores, lo comprado este mes y lo que se debe; al lado, el alta."""
    period = Period.from_request(request)
    organization = period.organization
    suppliers = Supplier.objects.for_org(organization)
    instance = get_object_or_404(suppliers, pk=pk) if pk else None
    form = SupplierForm(request.POST if request.method == 'POST' else None,
                        instance=instance, organization=organization)
    if request.method == 'POST' and form.is_valid():
        supplier = form.save(commit=False)
        supplier.organization = organization
        supplier.save()
        messages.success(request, f'Proveedor «{supplier.name}» guardado.')
        return redirect(f'{reverse("purchases:suppliers")}?{period.query()}')

    valid = PurchaseOrder.objects.for_org(organization).filter(
        status='received', cancelled_at__isnull=True)
    if period.one_branch:
        valid = valid.filter(branch=period.branch)

    def per_supplier(queryset):
        return dict(queryset.order_by().values_list('supplier_id').annotate(Sum('total')))

    bought = per_supplier(valid.filter(date__gte=period.today.replace(day=1)))
    owed = per_supplier(valid.filter(paid_on__isnull=True))
    rows = [
        {'supplier': supplier, 'bought': bought.get(supplier.pk, 0),
         'owed': owed.get(supplier.pk, 0), 'phone': _supplier_phone(supplier)}
        for supplier in suppliers.filter(Q(is_active=True) | Q(pk__in=list(owed))).order_by('name')
    ]
    return render(request, 'purchases/supplier_list.html', _context(
        period, 'suppliers', base_url=reverse('purchases:suppliers'),
        form=form, editing=instance, rows=rows))


def _reorder_url(period, order=None):
    url = f'{reverse("purchases:reorder")}?{period.query()}'
    return f'{url}&pedido={order.pk}' if order else url


@_purchases_view
def reorder(request):
    """Lo que hay que pedir y los pedidos en camino; con ?pedido=ID, su mensaje."""
    period = Period.from_request(request)
    groups = reorder_groups(period.organization, _branches(period))
    for group in groups:
        for row in group['rows']:
            product, stock = row['product'], row['stock']
            row['unit'] = row['presentation'].name if row['presentation'] else product.base_unit
            row['suggested'] = format_quantity(row['quantity']) if row['quantity'] else ''
            row['left'] = format_quantity(stock.quantity)
            row['minimum'] = format_quantity(stock.min_quantity)

    waiting = _own(period).filter(status='sent')
    if period.one_branch:
        waiting = waiting.filter(branch=period.branch)
    waiting = (waiting.select_related('supplier', 'branch')
               .prefetch_related('items__product', 'items__presentation').order_by('-pk'))
    sent = find(_own(period).filter(status='sent').select_related('supplier', 'branch'),
                request.GET.get('pedido'))
    extra = {}
    if sent:
        message = order_message(sent)
        phone = _supplier_phone(sent.supplier)
        extra = {'sent': sent, 'message': message, 'phone': phone,
                 'whatsapp': whatsapp_url(phone, message)}
    return render(request, 'purchases/reorder.html', _context(
        period, 'reorder', groups=groups, base_url=reverse('purchases:reorder'),
        waiting=[{'order': order, 'summary': _summary(order)} for order in waiting], **extra))


def _typed_order(group, typed):
    """Las cantidades escritas para un grupo; lo demás (presentación, costo) lo pone el servidor."""
    lines = []
    for row in group['rows']:
        product = row['product']
        raw = plain_number(typed.get(f'qty_{product.pk}', ''))
        if not raw.strip('0.'):
            continue  # vacío o cero: ese no se pide
        try:
            quantity = read_quantity(product, row['presentation'], raw)
        except (QuantityError, InvalidOperation) as error:
            raise PurchaseError(f'{product.name}: {error}') from None
        lines.append(Line(product, row['presentation'], quantity, row['cost']))
    return lines


@_purchases_view
@require_POST
def order_create(request):
    period = Period.from_request(request)
    groups = reorder_groups(period.organization, _branches(period))
    group = next(
        (group for group in groups
         if group['supplier'] and str(group['supplier'].pk) == request.POST.get('supplier')
         and str(group['branch'].pk) == request.POST.get('branch')), None)
    if group is None:
        messages.error(request, 'Esa lista ya cambió. Revísala y vuelve a intentar.')
        return redirect(_reorder_url(period))
    try:
        order = create_order(
            period.organization, supplier=group['supplier'], branch=group['branch'],
            lines=_typed_order(group, request.POST), user=request.user)
    except PurchaseError as error:
        messages.error(request, str(error))
        return redirect(_reorder_url(period))
    return redirect(_reorder_url(period, order))


@_purchases_view
@require_POST
def order_cancel(request, pk):
    period = Period.from_request(request)
    order = get_object_or_404(_own(period), pk=pk)
    try:
        cancel_order(order, user=request.user)
    except PurchaseError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f'Pedido {order.number} cancelado.')
    return redirect(_reorder_url(period))
