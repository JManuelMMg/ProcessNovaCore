"""Pantallas de Clientes: la lista, «Sin venir», los segmentos y la ficha.

Los tres roles entran; el empleado de caja no ve montos y solo el administrador y el encargado
eliminan (`services.Scope` y los permisos `crm_amounts` y `crm_delete`).
"""
from datetime import timedelta
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.inventory.purchasing import whatsapp_url

from core.permissions import permission_required, tenant_required

from . import services
from .forms import CustomerForm, SegmentForm
from .models import Customer, Interaction, Segment


def _crm(view):
    return login_required(tenant_required(permission_required('crm')(view)))


def _url(name, scope, **params):
    """La dirección de una pestaña conservando la sucursal elegida."""
    params = {key: value for key, value in params.items() if value not in ('', None)}
    if scope.query:
        params['sucursal'] = scope.filter_branch.pk
    return reverse(name) + (f'?{urlencode(params)}' if params else '')


def _context(scope, tab, everyone, **extra):
    """Lo que usa el encabezado de Clientes: la sucursal, la pestaña y cuántos faltan por escribir."""
    return {'scope': scope, 'tab': tab, 'gone_count': services.gone_count(everyone, timezone.now()),
            'tab_urls': {name: _url(f'crm:{name}', scope) for name in ('customer_list', 'gone_list', 'segment_list')},
            **extra}


@_crm
def customer_list(request):
    scope = services.Scope.from_request(request)
    rows = services.customer_rows(scope)
    q = request.GET.get('q', '').strip()[:100]
    segment = request.GET.get('segmento', '')
    found = services.search_rows(rows, q, segment)
    chips = [{'label': label, 'count': count, 'active': key == segment,
              'url': _url('crm:customer_list', scope, q=q, segmento=key)}
             for label, key, count in services.segment_chips(
                 rows, Segment.objects.for_org(scope.organization).order_by('name'))]
    return render(request, 'crm/customer_list.html', _context(
        scope, 'list', rows, rows=found[:services.LIST_LIMIT], found=len(found),
        capped=len(found) > services.LIST_LIMIT, limit=services.LIST_LIMIT,
        kpis=services.kpis(rows), chips=chips, q=q, segment=segment))


@_crm
def gone_list(request):
    scope = services.Scope.from_request(request)
    rows = services.customer_rows(scope)
    try:
        days = int(request.GET.get('dias', services.ACTIVE_DAYS))
    except ValueError:
        days = services.ACTIVE_DAYS
    if days not in services.GONE_CHOICES:
        days = services.ACTIVE_DAYS
    cards = services.gone_rows(rows, days, timezone.now())
    liked = services.favorites(scope, [row.customer for row in cards])
    for row in cards:
        row.favorites = liked.get(row.customer.pk, [])
        row.can_whatsapp = services.can_whatsapp(row.customer.phone)
        row.message = services.whatsapp_text(row.customer, scope.organization)
        row.wa_base = whatsapp_url(row.customer.phone, '')
    return render(request, 'crm/gone_list.html', _context(
        scope, 'gone', rows, cards=cards, days=days, choices=services.GONE_CHOICES))


@_crm
@require_POST
def customer_whatsapp(request, pk):
    """Anota que se le escribió por WhatsApp (lo esconde de «Sin venir» una semana).

    Con JavaScript la pantalla abre WhatsApp y aquí solo se anota; sin él, se anota y se redirige
    a WhatsApp con el mensaje escrito. El sistema nunca envía nada.
    """
    customer = get_object_or_404(Customer.objects.for_org(request.organization), pk=pk)
    fetched = request.headers.get('X-Requested-With') == 'fetch'
    if not services.can_whatsapp(customer.phone):
        if fetched:
            return JsonResponse({'ok': False, 'error': 'Este cliente no tiene un celular válido.'}, status=400)
        messages.error(request, 'Este cliente no tiene un celular válido para WhatsApp.')
        return redirect('crm:customer_detail', pk=customer.pk)
    recent = timezone.now() - timedelta(seconds=services.NOTE_DEDUP_SECONDS)
    if not Interaction.objects.filter(customer=customer, type='whatsapp', created_at__gte=recent).exists():
        Interaction.objects.create(
            organization=request.organization, customer=customer, type='whatsapp',
            notes=services.WHATSAPP_NOTE, created_by=request.user)
    if fetched:
        return JsonResponse({'ok': True})
    text = request.POST.get('message', '').strip()[:1000] or services.whatsapp_text(customer, request.organization)
    return redirect(whatsapp_url(customer.phone, text))


@login_required
@tenant_required
@permission_required('crm')
def customer_detail(request, pk):
    customer = get_object_or_404(Customer.objects.for_org(request.organization), pk=pk)
    interactions = customer.interactions.select_related('created_by')
    sales = customer.sales.filter(status='paid').select_related('branch')
    return render(request, 'crm/customer_detail.html', {
        'customer': customer,
        'interactions': interactions,
        'sales': sales
    })


@login_required
@tenant_required
@permission_required('crm')
def customer_create(request):
    if request.method == 'POST':
        form = CustomerForm(request.POST, organization=request.organization)
        if form.is_valid():
            customer = form.save(commit=False)
            customer.organization = request.organization
            customer.save()
            messages.success(request, 'Cliente creado exitosamente.')
            return redirect('crm:customer_detail', pk=customer.pk)
    else:
        form = CustomerForm(organization=request.organization)
    return render(request, 'crm/customer_form.html', {'form': form, 'title': 'Nuevo Cliente'})


@login_required
@tenant_required
@permission_required('crm')
def customer_edit(request, pk):
    customer = get_object_or_404(Customer.objects.for_org(request.organization), pk=pk)
    if request.method == 'POST':
        form = CustomerForm(request.POST, instance=customer, organization=request.organization)
        if form.is_valid():
            form.save()
            messages.success(request, 'Cliente actualizado exitosamente.')
            return redirect('crm:customer_detail', pk=customer.pk)
    else:
        form = CustomerForm(instance=customer, organization=request.organization)
    return render(request, 'crm/customer_form.html', {'form': form, 'title': 'Editar Cliente'})


@login_required
@tenant_required
@permission_required('crm')
def customer_delete(request, pk):
    customer = get_object_or_404(Customer.objects.for_org(request.organization), pk=pk)
    if request.method == 'POST':
        customer.delete()
        messages.success(request, 'Cliente eliminado exitosamente.')
        return redirect('crm:customer_list')
    return render(request, 'confirm_delete.html', {'object': customer, 'title': 'Eliminar Cliente'})


@_crm
def segment_list(request):
    scope = services.Scope.from_request(request)
    form = SegmentForm(request.POST or None, organization=scope.organization)
    if request.method == 'POST' and form.is_valid():
        segment = form.save(commit=False)
        segment.organization = scope.organization
        segment.save()
        messages.success(request, f'Segmento «{segment.name}» guardado. Ya lo puedes elegir en la ficha de cada cliente.')
        return redirect(_url('crm:segment_list', scope))
    rows = services.customer_rows(scope)
    table = services.segment_rows(rows, Segment.objects.for_org(scope.organization).order_by('name'))
    for line in table:
        key = line['segment'].pk if line['segment'] else 'sin'
        line['url'] = _url('crm:customer_list', scope, segmento=key)
    return render(request, 'crm/segment_list.html', _context(scope, 'segments', rows, form=form, table=table))
