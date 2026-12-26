from decimal import Decimal
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.http import require_GET
from django.db.models import Sum, Count
from django.db.models.functions import TruncDate
from core.permissions import permission_required, tenant_required
from .models import Shipment, Route, Carrier, Order, OrderItem, Vehicle
from apps.inventory.models import Product
from apps.inventory.services import StockError, lock_stock, move_stock
from apps.inventory.units import QuantityError, parse_quantity
from apps.crm.models import Customer
from apps.sales.models import Sale, SaleItem
from apps.finance.templatetags.money import money
from django.utils import timezone
from datetime import timedelta


def _counts(queryset, groups):
    """Cuántos registros caen en cada grupo de estados: [{'label', 'value'}]."""
    totals = dict(queryset.values_list('status').order_by().annotate(n=Count('pk')))
    return [{'label': label, 'value': sum(totals.get(s, 0) for s in states)} for label, states in groups]


ORDER_STAGES = (
    ('Pendiente', ('pending',)),
    ('Confirmado', ('confirmed',)),
    ('En proceso', ('processing',)),
    ('Enviado', ('shipped',)),
    ('Entregado', ('delivered',)),
)

SHIPMENT_STAGES = (
    ('Por salir', ('draft', 'ready')),
    ('En camino', ('picked_up', 'in_transit', 'out_for_delivery')),
    ('Entregado', ('delivered',)),
    ('Con problema', ('failed', 'returned', 'cancelled')),
)


def _daily(queryset, days=14):
    """Registros creados por día, del más antiguo a hoy, incluyendo los días en cero."""
    today = timezone.localdate()
    dates = [today - timedelta(days=n) for n in range(days - 1, -1, -1)]
    totals = dict(
        queryset.filter(created_at__date__gte=dates[0])
        .annotate(day=TruncDate('created_at')).values_list('day').order_by().annotate(n=Count('pk'))
    )
    return [{'label': date.strftime('%d/%m'), 'value': totals.get(date, 0)} for date in dates]


SOON = (
    ('Vehículos', 'Tus unidades, su capacidad y mantenimiento.'),
    ('Rutas', 'Recorridos de reparto con sus paradas.'),
    ('Paqueterías', 'Envíos con transportistas externos.'),
)


@login_required
@tenant_required
@permission_required('logistics')
def shipment_list(request):
    shipments = Shipment.objects.for_org(request.organization).select_related('order', 'carrier', 'route')
    return render(request, 'logistics/shipment_list.html', {
        'shipments': shipments,
        'summary': [(row['label'], row['value']) for row in _counts(shipments, SHIPMENT_STAGES)],
        'by_stage': _counts(shipments, SHIPMENT_STAGES),
        'by_day': _daily(shipments),
        'soon': SOON,
    })

@login_required
@tenant_required
@permission_required('logistics')
def shipment_detail(request, pk):
    shipment = get_object_or_404(Shipment.objects.for_org(request.organization).select_related('order', 'carrier', 'route', 'package'), pk=pk)
    trackings = shipment.trackings.all()
    return render(request, 'logistics/shipment_detail.html', {
        'shipment': shipment,
        'trackings': trackings
    })


@login_required
@tenant_required
@permission_required('logistics')
def update_shipment_status(request, pk):
    if request.method == 'POST':
        shipment = get_object_or_404(Shipment.objects.for_org(request.organization), pk=pk)
        new_status = request.POST.get('status')
        status_message = request.POST.get('status_message', '')
        
        if new_status in dict(Shipment.STATUS_CHOICES):
            shipment.status = new_status
            shipment.status_message = status_message
            
            # Registrar tracking
            from .models import ShipmentTracking
            ShipmentTracking.objects.create(
                organization=request.organization,
                shipment=shipment,
                status=new_status,
                status_message=status_message,
                tracked_by=request.user.get_full_name() or request.user.username
            )
            
            shipment.save()
            messages.success(request, 'Estado del envío actualizado.')
        return redirect('logistics:shipment_detail', pk=pk)
    return redirect('logistics:shipment_list')


@login_required
@tenant_required
@permission_required('logistics')
def route_list(request):
    routes = Route.objects.for_org(request.organization).select_related('origin')
    return render(request, 'logistics/route_list.html', {'routes': routes})


@login_required
@tenant_required
@permission_required('logistics')
def carrier_list(request):
    carriers = Carrier.objects.for_org(request.organization).filter(is_active=True)
    return render(request, 'logistics/carrier_list.html', {'carriers': carriers})


@login_required
@tenant_required
@permission_required('logistics')
def vehicle_list(request):
    vehicles = Vehicle.objects.for_org(request.organization)
    return render(request, 'logistics/vehicle_list.html', {'vehicles': vehicles})


@login_required
@tenant_required
@permission_required('logistics')
def vehicle_detail(request, pk):
    vehicle = get_object_or_404(Vehicle.objects.for_org(request.organization), pk=pk)
    return render(request, 'logistics/vehicle_detail.html', {'vehicle': vehicle})


@login_required
@tenant_required
@permission_required('logistics')
def vehicle_create(request):
    if request.method == 'POST':
        vehicle = Vehicle.objects.create(
            organization=request.organization,
            name=request.POST.get('name'),
            plate=request.POST.get('plate'),
            type=request.POST.get('type'),
            status=request.POST.get('status'),
            capacity_kg=request.POST.get('capacity_kg') or None,
            capacity_volume=request.POST.get('capacity_volume') or None,
            model=request.POST.get('model'),
            year=request.POST.get('year') or None,
            driver_name=request.POST.get('driver_name'),
            driver_phone=request.POST.get('driver_phone'),
            last_maintenance_date=request.POST.get('last_maintenance_date') or None,
            next_maintenance_date=request.POST.get('next_maintenance_date') or None,
            notes=request.POST.get('notes')
        )
        messages.success(request, 'Vehículo creado exitosamente!')
        return redirect('logistics:vehicle_detail', pk=vehicle.pk)
    return render(request, 'logistics/vehicle_form.html', {'editing': False})


@login_required
@tenant_required
@permission_required('logistics')
def vehicle_edit(request, pk):
    vehicle = get_object_or_404(Vehicle.objects.for_org(request.organization), pk=pk)
    if request.method == 'POST':
        vehicle.name = request.POST.get('name')
        vehicle.plate = request.POST.get('plate')
        vehicle.type = request.POST.get('type')
        vehicle.status = request.POST.get('status')
        vehicle.capacity_kg = request.POST.get('capacity_kg') or None
        vehicle.capacity_volume = request.POST.get('capacity_volume') or None
        vehicle.model = request.POST.get('model')
        vehicle.year = request.POST.get('year') or None
        vehicle.driver_name = request.POST.get('driver_name')
        vehicle.driver_phone = request.POST.get('driver_phone')
        vehicle.last_maintenance_date = request.POST.get('last_maintenance_date') or None
        vehicle.next_maintenance_date = request.POST.get('next_maintenance_date') or None
        vehicle.notes = request.POST.get('notes')
        vehicle.save()
        messages.success(request, 'Vehículo actualizado exitosamente!')
        return redirect('logistics:vehicle_detail', pk=vehicle.pk)
    return render(request, 'logistics/vehicle_form.html', {'editing': True, 'vehicle': vehicle})


@login_required
@tenant_required
@permission_required('logistics')
def order_list(request):
    orders = Order.objects.for_org(request.organization).select_related('customer')
    by_stage = _counts(orders, ORDER_STAGES)
    open_orders = orders.filter(status__in=FULFILLABLE_STATUSES)
    board = [
        {'label': label, 'orders': [o for o in orders if o.status in states]}
        for label, states in ORDER_STAGES
    ]
    return render(request, 'logistics/order_list.html', {
        'orders': orders,
        'summary': (
            ('Por surtir', open_orders.count()),
            ('Monto por surtir', money(open_orders.aggregate(total=Sum('total'))['total'] or 0)),
            ('Enviados', orders.filter(status='shipped').count()),
            ('Entregados', orders.filter(status='delivered').count()),
        ),
        'by_stage': by_stage,
        'by_day': _daily(orders),
        'board': board,
        'soon': SOON,
    })

@login_required
@tenant_required
@permission_required('logistics')
def order_detail(request, pk):
    order = get_object_or_404(Order.objects.for_org(request.organization).select_related('customer'), pk=pk)
    items = order.items.select_related('product')
    return render(request, 'logistics/order_detail.html', {'order': order, 'items': items})


@login_required
@tenant_required
@permission_required('logistics')
def order_create(request):
    if request.method == 'POST':
        try:
            with transaction.atomic():
                # Crear pedido
                customer_id = request.POST.get('customer')
                customer = get_object_or_404(Customer.objects.for_org(request.organization), pk=customer_id)
            
                order = Order.objects.create(
                    organization=request.organization,
                    customer=customer,
                    status='pending',
                    date=timezone.now().date(),
                    created_by=request.user
                )
            
                # Generar número de pedido
                order.number = f"ORD-{timezone.now().year}-{str(order.pk).zfill(6)}"
                order.save()
            
                # Añadir items
                product_ids = request.POST.getlist('products')
                quantities = request.POST.getlist('quantities')
            
                for product_id, qty in zip(product_ids, quantities):
                    if product_id and qty:
                        product = get_object_or_404(Product.objects.for_org(request.organization), pk=product_id)
                        OrderItem.objects.create(
                            organization=request.organization,
                            order=order,
                            product=product,
                            quantity=parse_quantity(qty, product.base_unit),
                            price=product.price,
                            tax_rate=product.effective_tax_rate,
                        )
            
                order.calculate_totals()
                messages.success(request, 'Pedido creado exitosamente.')
                return redirect('logistics:order_detail', pk=order.pk)
        except QuantityError as error:
            # No queda un pedido a medias.
            messages.error(request, f'Revisa las cantidades del pedido. {error}')
        except ValueError:
            messages.error(request, 'Revisa las cantidades del pedido.')
    
    customers = Customer.objects.for_org(request.organization)
    products = Product.objects.for_org(request.organization).filter(is_active=True)
    return render(request, 'logistics/order_form.html', {
        'customers': customers,
        'products': products,
        'editing': False
    })


FULFILLABLE_STATUSES = ('pending', 'confirmed', 'processing')


class FulfillError(Exception):
    pass


def _fulfill_order(request, pk):
    """Convierte un pedido en venta y descuenta stock. Debe ir dentro de una transacción."""
    order = Order.objects.for_org(request.organization).select_for_update().get(pk=pk)
    if order.status not in FULFILLABLE_STATUSES:
        raise FulfillError('Este pedido ya fue surtido o está cancelado.')
    if not request.branch:
        raise FulfillError('No hay una sucursal activa seleccionada.')
    items = list(order.items.select_related('product'))
    if not items:
        raise FulfillError('El pedido no tiene productos.')

    # Validar todo antes de escribir; un producto puede venir en varias líneas.
    # Las cantidades de un pedido ya están en la unidad base. Los servicios no usan stock.
    needed = {}
    for item in items:
        if item.product.type == 'product':
            needed[item.product] = needed.get(item.product, 0) + item.quantity
    try:
        stocks = lock_stock(request.organization, request.branch, needed)
    except StockError as error:
        raise FulfillError(str(error)) from None

    sale = Sale.objects.create(
        organization=request.organization,
        branch=request.branch,
        customer=order.customer,
        order=order,
        created_by=request.user,
        status='draft',
        type='wholesale',
        shipping_cost=order.shipping_cost,
        discount=order.discount,
    )
    for item in items:
        sale_item = SaleItem.objects.create(
            organization=request.organization,
            sale=sale,
            product=item.product,
            quantity=item.quantity,
            unit_factor=Decimal('1'),
            unit_price=item.price,
            discount_amount=item.discount,
            tax_rate=item.tax_rate,
            price_includes_tax=item.price_includes_tax,
        )
        stock = stocks.get(item.product)
        if stock:
            move_stock(
                stock, 'out', sale_item.base_quantity,
                user=request.user, reference=f'Venta por pedido {order.number}',
            )

    # El ingreso se genera al pasar a "pagada", ya con el total calculado.
    sale.calculate_total()
    sale.status = 'paid'
    sale.save()
    order.status = 'shipped'
    order.save()
    return sale


@login_required
@tenant_required
@permission_required('logistics')
def order_fulfill(request, pk):
    order = get_object_or_404(Order.objects.for_org(request.organization), pk=pk)
    if request.method == 'POST':
        try:
            with transaction.atomic():
                sale = _fulfill_order(request, order.pk)
        except (FulfillError, QuantityError) as error:
            messages.error(request, str(error))
            return redirect('logistics:order_detail', pk=order.pk)
        messages.success(request, f'Pedido surtido exitosamente! Venta creada: {sale.number}')
        return redirect('sales:sale_detail', pk=sale.pk)
    return render(request, 'logistics/order_confirm_fulfill.html', {'order': order})


@login_required
@tenant_required
@permission_required('logistics')
def logistics_analytics(request):
    """Logistics analytics view."""
    today = timezone.localdate()
    start_month = today - timedelta(days=30)

    shipments = Shipment.objects.for_org(request.organization).filter(created_at__date__gte=start_month)
    total_shipments = shipments.count()
    delivered_shipments = shipments.filter(status='delivered').count()
    failed_shipments = shipments.filter(status__in=['failed', 'returned']).count()
    in_transit_shipments = shipments.filter(status__in=['picked_up', 'in_transit', 'out_for_delivery']).count()
    total_shipping_cost = shipments.aggregate(Sum('shipping_cost'))['shipping_cost__sum'] or 0

    orders = Order.objects.for_org(request.organization).filter(created_at__date__gte=start_month)
    total_orders = orders.count()
    pending_orders = orders.filter(status='pending').count()

    return render(request, 'logistics/analytics.html', {
        'total_shipments': total_shipments,
        'delivered_shipments': delivered_shipments,
        'failed_shipments': failed_shipments,
        'in_transit_shipments': in_transit_shipments,
        'total_shipping_cost': float(total_shipping_cost),
        'total_orders': total_orders,
        'pending_orders': pending_orders
    })


@login_required
@tenant_required
@permission_required('logistics')
@require_GET
def api_logistics_stats(request):
    """Logistics analytics API endpoint."""
    today = timezone.localdate()
    start_month = today - timedelta(days=30)

    shipments = Shipment.objects.for_org(request.organization).filter(created_at__date__gte=start_month)
    total_shipments = shipments.count()
    delivered_shipments = shipments.filter(status='delivered').count()
    failed_shipments = shipments.filter(status__in=['failed', 'returned']).count()
    in_transit_shipments = shipments.filter(status__in=['picked_up', 'in_transit', 'out_for_delivery']).count()
    total_shipping_cost = shipments.aggregate(Sum('shipping_cost'))['shipping_cost__sum'] or 0

    orders = Order.objects.for_org(request.organization).filter(created_at__date__gte=start_month)
    total_orders = orders.count()
    pending_orders = orders.filter(status='pending').count()

    return JsonResponse({
        'total_shipments': total_shipments,
        'delivered_shipments': delivered_shipments,
        'failed_shipments': failed_shipments,
        'in_transit_shipments': in_transit_shipments,
        'total_shipping_cost': float(total_shipping_cost),
        'total_orders': total_orders,
        'pending_orders': pending_orders
    })
