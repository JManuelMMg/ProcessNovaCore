"""Traspasos entre sucursales, caducidades y promociones."""
from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from apps.users.models import Branch
from core.permissions import permission_required, tenant_required

from .models import Batch, Product, Stock, StockMovement
from .services import StockError, add_stock, lock_stock, move_stock, read_quantity
from .units import QuantityError, format_quantity

SOON_DAYS = 30


def _manager(view):
    return login_required(tenant_required(permission_required('inventory_edit')(view)))


def _find(queryset, value):
    return queryset.filter(pk=value).first() if str(value).isdecimal() else None


def _products(org):
    return Product.objects.for_org(org).filter(is_active=True, type='product').order_by('name')


def _my_branches(request):
    """El encargado solo mueve lo de su sucursal; el administrador, cualquiera."""
    branches = Branch.objects.for_org(request.organization).filter(is_active=True).order_by('name')
    if request.user_role != 'admin_central' and request.branch:
        return branches.filter(pk=request.branch.pk)
    return branches


@_manager
def transfer(request):
    org = request.organization
    branches = Branch.objects.for_org(org).filter(is_active=True).order_by('name')
    origins = _my_branches(request)
    if request.method == 'POST':
        origin = _find(origins, request.POST.get('origin'))
        target = _find(branches, request.POST.get('target'))
        product = _find(_products(org), request.POST.get('product'))
        if not (origin and target and product) or origin == target:
            messages.error(request, 'Elige el producto y dos sucursales distintas.')
        else:
            try:
                quantity = read_quantity(product, None, request.POST.get('quantity'))
                with transaction.atomic():
                    source = lock_stock(org, origin, {product: quantity})[product]
                    reference = f'Traspaso de {origin.name} a {target.name}'[:255]
                    add_stock(product, target, str(quantity), user=request.user, reference=reference)
                    # La entrada de `add_stock` y la salida quedan como traspaso, no como compra.
                    move_stock(source, 'transfer', -quantity, user=request.user, reference=reference)
                    StockMovement.objects.for_org(org).filter(
                        product=product, reference=reference, type='in').update(type='transfer')
            except (QuantityError, StockError) as error:
                messages.error(request, str(error))
            else:
                messages.success(
                    request, f'Pasaron {format_quantity(quantity)} de {product.name} a {target.name}.')
                return redirect('inventory:transfer')
    recent = (StockMovement.objects.for_org(org).filter(type='transfer', quantity__gt=0,
                                                        stock__branch__in=branches)
              .select_related('product', 'stock__branch', 'created_by')[:30])
    return render(request, 'inventory/transfer.html', {
        'branches': branches, 'origins': origins, 'products': _products(org), 'recent': recent,
    })


@_manager
def expiry(request):
    org, branch = request.organization, request.branch
    if request.method == 'POST':
        product = _find(_products(org), request.POST.get('product'))
        date = parse_date(request.POST.get('expiry_date') or '')
        stock = (Stock.objects.for_org(org).filter(product=product, branch=branch).order_by('pk').first()
                 if product and branch else None)
        if not product or not date:
            messages.error(request, 'Elige el producto y la fecha de caducidad.')
        elif not stock:
            messages.error(request, 'Ese producto no tiene existencias registradas en esta sucursal.')
        else:
            try:
                quantity = read_quantity(product, None, request.POST.get('quantity'))
            except QuantityError as error:
                messages.error(request, str(error))
            else:
                number = ' '.join(request.POST.get('batch_number', '').split())[:80]
                number = number or f'{date:%Y%m%d}-{branch.pk}'
                Batch.objects.update_or_create(
                    organization=org, product=product, batch_number=number,
                    defaults={'stock': stock, 'quantity': quantity, 'expiry_date': date})
                messages.success(request, 'Caducidad anotada.')
                return redirect('inventory:expiry')
    today = timezone.localdate()
    lots = (Batch.objects.for_org(org).filter(expiry_date__isnull=False)
            .select_related('product', 'stock__branch').order_by('expiry_date'))
    if branch:
        lots = lots.filter(stock__branch=branch)
    return render(request, 'inventory/expiry.html', {
        'lots': lots[:200], 'products': _products(org), 'branch': branch,
        'today': today, 'soon': today + timedelta(days=SOON_DAYS),
    })


@_manager
@require_POST
def expiry_remove(request, pk):
    lots = Batch.objects.for_org(request.organization)
    if request.user_role != 'admin_central' and request.branch:
        lots = lots.filter(stock__branch=request.branch)
    get_object_or_404(lots, pk=pk).delete()
    messages.success(request, 'Se quitó de la lista.')
    return redirect('inventory:expiry')


@_manager
def promotions(request):
    org = request.organization
    today = timezone.localdate()
    if request.method == 'POST':
        product = _find(Product.objects.for_org(org).filter(is_active=True), request.POST.get('product'))
        percent = request.POST.get('percent', '')
        until = parse_date(request.POST.get('until') or '')
        if request.POST.get('remove') and product:
            Product.objects.filter(pk=product.pk).update(promo_percent=None, promo_until=None)
            messages.success(request, 'Promoción quitada.')
        elif not (product and percent.isdecimal() and 1 <= int(percent) <= 90 and until and until >= today):
            messages.error(request, 'Elige el producto, un descuento de 1 a 90 % y una fecha que no haya pasado.')
            return redirect('inventory:promotions')
        else:
            product.promo_percent, product.promo_until = Decimal(percent), until
            product.save(update_fields=['promo_percent', 'promo_until', 'updated_at'])
            messages.success(request, f'{product.name} queda en ${product.sale_price:,.2f}.')
        return redirect('inventory:promotions')
    return render(request, 'inventory/promotions.html', {
        'products': Product.objects.for_org(org).filter(is_active=True).order_by('name'),
        'active': Product.objects.for_org(org).filter(promo_until__gte=today).order_by('promo_until'),
        'today': today,
    })
