from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.views.decorators.http import require_POST, require_GET
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from datetime import timedelta
from django.db import IntegrityError, transaction
from django.db.models import Sum, Q
from decimal import Decimal
import json

from core.permissions import permission_required, tenant_required
from .models import Product, Stock, StockMovement, Category
from .forms import ProductForm, CategoryForm, PresentationFormSet
from .services import move_stock


def _products_qs(request):
    return Product.objects.for_org(request.organization)


def _stocks_qs(request):
    qs = Stock.objects.for_org(request.organization).select_related('product', 'branch')
    if request.user_role != 'admin_central' and request.branch:
        qs = qs.filter(branch=request.branch)
    return qs


@login_required
@tenant_required
@permission_required('inventory_view')
def product_list(request):
    products = _products_qs(request).select_related('category')
    return render(request, 'inventory/product_list.html', {'products': products})


@login_required
@tenant_required
@permission_required('inventory_view')
def product_detail(request, pk):
    product = get_object_or_404(_products_qs(request), pk=pk)
    stocks = product.stocks.select_related('branch').all()
    if request.user_role != 'admin_central' and request.branch:
        stocks = stocks.filter(branch=request.branch)
    movements = product.movements.select_related('stock', 'created_by').all()[:50]
    return render(request, 'inventory/product_detail.html', {
        'product': product,
        'stocks': stocks,
        'movements': movements,
    })


def _resolve_category(form, organization):
    new_name = form.cleaned_data.get('new_category_name', '').strip()
    if new_name:
        category, _ = Category.objects.get_or_create(
            organization=organization,
            name=new_name,
            defaults={'description': ''},
        )
        return category
    return form.cleaned_data.get('category')


@login_required
@tenant_required
@permission_required('inventory_create')
def category_list(request):
    categories = Category.objects.for_org(request.organization).select_related('parent')
    return render(request, 'inventory/category_list.html', {'categories': categories})


@login_required
@tenant_required
@permission_required('inventory_create')
def category_create(request):
    if request.method == 'POST':
        form = CategoryForm(request.POST, organization=request.organization)
        if form.is_valid():
            category = form.save(commit=False)
            category.organization = request.organization
            category.save()
            messages.success(request, f'Categoría "{category.name}" creada.')
            next_url = request.GET.get('next') or request.POST.get('next')
            if next_url and url_has_allowed_host_and_scheme(
                next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure(),
            ):
                return redirect(next_url)
            return redirect('inventory:category_list')
    else:
        form = CategoryForm(organization=request.organization)
    return render(request, 'inventory/category_form.html', {'form': form})


@login_required
@tenant_required
@permission_required('inventory_create')
@require_POST
def api_create_category(request):
    data = json.loads(request.body)
    name = data.get('name', '').strip()
    if not name:
        return JsonResponse({'error': 'El nombre es requerido'}, status=400)
    category, created = Category.objects.get_or_create(
        organization=request.organization,
        name=name,
        defaults={'description': data.get('description', '')},
    )
    return JsonResponse({
        'id': category.id,
        'name': category.name,
        'created': created,
    })


def _add_initial_stock(request, product, quantity):
    stock, _ = Stock.objects.get_or_create(
        product=product,
        branch=request.branch,
        organization=request.organization,
        defaults={'quantity': Decimal('0')},
    )
    move_stock(stock, 'in', quantity, user=request.user, reference='Alta de producto')


def _save_product(request, form, presentations):
    """Guarda producto, presentaciones y stock inicial: todo o nada."""
    creating = form.instance.pk is None
    with transaction.atomic():
        product = form.save(commit=False)
        product.category = _resolve_category(form, request.organization)
        product.save()
        presentations.save()
        initial_stock = form.cleaned_data.get('initial_stock')
        if creating and initial_stock and request.branch:
            _add_initial_stock(request, product, initial_stock)
    return product


def _product_page(request, product=None):
    """Alta (sin `product`) o edición de un producto con sus presentaciones."""
    editing = product is not None
    instance = product if editing else Product(organization=request.organization)
    data = request.POST if request.method == 'POST' else None
    form = ProductForm(data, instance=instance, organization=request.organization)
    presentations = PresentationFormSet(data, instance=instance)
    if data is not None:
        # El formulario va primero: el formset usa la unidad y el código que deja en instance.
        form_ok = form.is_valid()
        if presentations.is_valid() and form_ok:
            try:
                saved = _save_product(request, form, presentations)
            except IntegrityError:
                # Otra petición guardó el mismo SKU o código entre la revisión y el guardado.
                form.add_error(
                    None, 'No se pudo guardar: el SKU o el código de barras ya está en uso.',
                )
            else:
                done = 'actualizado' if editing else 'creado correctamente'
                messages.success(request, f'Producto "{saved.name}" {done}.')
                return redirect('inventory:product_detail', pk=saved.pk)
    context = {
        'form': form,
        'presentations': presentations,
        'categories': Category.objects.for_org(request.organization),
    }
    if editing:
        context.update(product=product, editing=True)
    return render(request, 'inventory/product_form.html', context)


@login_required
@tenant_required
@permission_required('inventory_create')
def product_create(request):
    return _product_page(request)


@login_required
@tenant_required
@permission_required('inventory_edit')
def product_edit(request, pk):
    """Editar un producto existente."""
    return _product_page(request, get_object_or_404(_products_qs(request), pk=pk))


@login_required
@tenant_required
@permission_required('inventory_view')
def stock_list(request):
    stocks = _stocks_qs(request)
    return render(request, 'inventory/stock_list.html', {'stocks': stocks})


@login_required
@tenant_required
@permission_required('inventory_create')
def stock_intake(request):
    products = _products_qs(request).filter(is_active=True).order_by('name')
    return render(request, 'inventory/stock_intake.html', {
        'products': products
    })


@login_required
@tenant_required
@permission_required('inventory_view')
def movement_list(request):
    movements = StockMovement.objects.for_org(request.organization).select_related(
        'product', 'stock', 'created_by'
    )
    if request.user_role != 'admin_central' and request.branch:
        movements = movements.filter(stock__branch=request.branch)
    return render(request, 'inventory/movement_list.html', {'movements': movements[:100]})


@login_required
@tenant_required
@permission_required('inventory_create')
@require_POST
def api_quick_create(request):
    data = json.loads(request.body)
    barcode = data.get('barcode', '').strip()
    name = data.get('name', '').strip()
    price = data.get('price', 0)
    quantity = int(data.get('quantity', 1))
    sku = data.get('sku', '').strip() or barcode

    if not barcode or not name:
        return JsonResponse({'error': 'Código de barras y nombre son requeridos'}, status=400)

    existing = _products_qs(request).filter(barcode=barcode).first()
    if existing:
        return JsonResponse({
            'product': {
                'id': existing.id,
                'name': existing.name,
                'price': float(existing.price),
                'sku': existing.sku,
                'barcode': existing.barcode,
            },
            'created': False,
        })

    product = Product.objects.create(
        organization=request.organization,
        name=name,
        sku=sku,
        barcode=barcode,
        price=price,
        cost=data.get('cost') or None,
    )

    if request.branch and quantity > 0:
        stock, _ = Stock.objects.get_or_create(
            product=product,
            branch=request.branch,
            organization=request.organization,
            defaults={'quantity': 0},
        )
        stock.quantity += quantity
        stock.save()
        qty_before = stock.quantity - quantity
        StockMovement.objects.create(
            product=product,
            stock=stock,
            type='in',
            quantity=quantity,
            quantity_before=qty_before,
            quantity_after=stock.quantity,
            reference='Alta rápida por escaneo',
            organization=request.organization,
            created_by=request.user,
        )

    return JsonResponse({
        'product': {
            'id': product.id,
            'name': product.name,
            'price': float(product.price),
            'sku': product.sku,
            'barcode': product.barcode,
        },
        'created': True,
    })


@login_required
@tenant_required
@permission_required('inventory_create')
@require_POST
def api_add_stock(request):
    data = json.loads(request.body)
    barcode = data.get('barcode', '').strip()
    product_id = data.get('product_id')
    quantity = int(data.get('quantity', 1))

    product = None
    if product_id:
        product = _products_qs(request).filter(pk=product_id).first()
    elif barcode:
        product = _products_qs(request).filter(
            Q(barcode__iexact=barcode) | Q(sku__iexact=barcode)
        ).first()
    if not product:
        return JsonResponse({'error': 'Producto no encontrado'}, status=404)
    if not request.branch:
        return JsonResponse({'error': 'No hay sucursal activa'}, status=400)

    stock, _ = Stock.objects.get_or_create(
        product=product,
        branch=request.branch,
        organization=request.organization,
        defaults={'quantity': 0},
    )
    stock.quantity += quantity
    stock.save()
    qty_before = stock.quantity - quantity  # ya se sumó arriba
    StockMovement.objects.create(
        product=product,
        stock=stock,
        type='in',
        quantity=quantity,
        quantity_before=qty_before,
        quantity_after=stock.quantity,
        reference='Entrada por escaneo',
        organization=request.organization,
        created_by=request.user,
    )
    return JsonResponse({
        'success': True,
        'product_name': product.name,
        'new_quantity': float(stock.quantity),
    })


@login_required
@tenant_required
@permission_required('inventory_view')
def low_stock_alerts(request):
    """View to show low stock alerts."""
    stocks = _stocks_qs(request)
    low_stock = []
    for stock in stocks:
        if stock.quantity <= stock.min_quantity:
            low_stock.append(stock)
    return render(request, 'inventory/low_stock.html', {'low_stock': low_stock})


@login_required
@tenant_required
@permission_required('inventory_view')
@require_GET
def api_low_stock(request):
    """API endpoint to get low stock products."""
    stocks = _stocks_qs(request)
    low_stock_data = []
    for stock in stocks:
        if stock.quantity <= stock.min_quantity:
            low_stock_data.append({
                'product_id': stock.product.id,
                'product_name': stock.product.name,
                'product_sku': stock.product.sku,
                'stock_quantity': float(stock.quantity),
                'min_quantity': float(stock.min_quantity),
                'branch_name': stock.branch.name if stock.branch else 'General',
                'needs_restock': True
            })
    return JsonResponse({
        'low_stock': low_stock_data,
        'count': len(low_stock_data)
    })
