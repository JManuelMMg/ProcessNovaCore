"""Pantallas de Clientes: la lista, «Sin venir», los segmentos y la ficha.

Los tres roles entran; el empleado de caja no ve montos y solo el administrador y el encargado
eliminan (`services.Scope` y los permisos `crm_amounts` y `crm_delete`).
"""
from datetime import timedelta
from decimal import Decimal
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from apps.inventory.purchasing import whatsapp_url
from apps.sales.cash_views import read_money

from core.permissions import has_permission, permission_required, tenant_required

from . import credit, services
from .forms import CustomerForm, NoteForm, SegmentForm
from .models import SALE_NOTE_PREFIX, CreditEntry, Customer, Interaction, Segment


def _crm(view):
    return login_required(tenant_required(permission_required('crm')(view)))


def _credit(view):
    return login_required(tenant_required(permission_required('credit')(view)))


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


def _own_customer(request, pk):
    return get_object_or_404(Customer.objects.for_org(request.organization).select_related('segment'), pk=pk)


@_crm
def customer_detail(request, pk):
    scope = services.Scope.from_request(request)
    customer = _own_customer(request, pk)
    notes = (Interaction.objects.for_org(scope.organization).filter(customer=customer)
             .exclude(type='other', notes__startswith=SALE_NOTE_PREFIX)
             .select_related('created_by').order_by('-created_at')[:30])
    wa_url = (whatsapp_url(customer.phone, services.greeting_text(customer, scope.organization))
              if services.can_whatsapp(customer.phone) else '')
    return render(request, 'crm/customer_detail.html', {
        'scope': scope, 'customer': customer, 'wa_url': wa_url, 'notes': notes,
        'row': services.customer_rows(scope, only=customer)[0],
        'data': services.ficha(scope, customer),
        'note_types': NoteForm.base_fields['type'].choices,
        'balance': credit.balance(customer),
        'entries': (CreditEntry.objects.for_org(scope.organization).filter(customer=customer)
                    .select_related('sale', 'created_by')[:30]),
        'methods': credit.METHODS,
    })


def _customer_form(request, customer):
    form = CustomerForm(request.POST if request.method == 'POST' else None, instance=customer,
                        organization=request.organization,
                        can_limit=has_permission(request.user, 'crm_amounts'))
    if request.method == 'POST' and form.is_valid():
        saved = form.save(commit=False)
        saved.organization = request.organization
        saved.save()
        messages.success(request, f'«{saved.name}» guardado.')
        return redirect('crm:customer_detail', pk=saved.pk)
    more = ('email', 'rfc', 'address')
    open_more = any(form[name].value() or form[name].errors for name in more)
    return render(request, 'crm/customer_form.html', {'form': form, 'customer': customer, 'open_more': open_more})


@_crm
def customer_create(request):
    return _customer_form(request, None)


@_crm
def customer_edit(request, pk):
    return _customer_form(request, _own_customer(request, pk))


@_crm
@require_POST
def customer_note(request, pk):
    customer = _own_customer(request, pk)
    form = NoteForm(request.POST)
    if form.is_valid():
        Interaction.objects.create(
            organization=request.organization, customer=customer, created_by=request.user,
            type=form.cleaned_data['type'], notes=form.cleaned_data['notes'])
        messages.success(request, 'Nota guardada.')
    else:
        messages.error(request, 'No se guardó la nota: elige el tipo y escribe el texto (hasta 2000 letras).')
    return redirect('crm:customer_detail', pk=customer.pk)


@_credit
def debt_list(request):
    scope = services.Scope.from_request(request)
    owed = dict(CreditEntry.objects.for_org(scope.organization).values_list('customer')
                .annotate(total=Sum('amount')).exclude(total=0).order_by())
    rows = services.customer_rows(scope)
    debtors = sorted(((owed[row.customer.pk], row.customer) for row in rows if row.customer.pk in owed),
                     key=lambda pair: pair[0], reverse=True)
    return render(request, 'crm/debt_list.html', _context(
        scope, 'debt', rows, debtors=debtors,
        total=sum((amount for amount, _ in debtors if amount > 0), Decimal('0')),
        methods=credit.METHODS))


@_credit
@require_POST
def customer_payment(request, pk):
    """Abono a lo fiado."""
    customer = _own_customer(request, pk)
    amount = read_money(request.POST.get('amount'))
    method = request.POST.get('method')
    if amount is None or method not in dict(credit.METHODS):
        messages.error(request, 'No se anotó el abono: revisa el importe.')
    elif not request.branch:
        messages.error(request, 'Elige una sucursal antes de recibir el abono.')
    else:
        try:
            with transaction.atomic():
                locked = credit.lock(customer)
                credit.pay(locked, amount, method, request.branch, request.user)
        except credit.CreditError as error:
            messages.error(request, f'No se anotó el abono. {error}')
        else:
            messages.success(request, f'Abono de ${amount:,.2f} anotado.')
    # La ficha es parte de Clientes: sin ese módulo se regresa a la lista de deudas.
    if not has_permission(request.user, 'crm'):
        return redirect('crm:debt_list')
    return redirect('crm:customer_detail', pk=customer.pk)


@login_required
@tenant_required
@permission_required('crm_delete')
@require_POST
def customer_delete(request, pk):
    """Elimina al cliente; sus ventas quedan sin nombre. Con facturas, pedidos u oportunidades no."""
    customer = _own_customer(request, pk)
    blockers = [label for label, related in (
        ('facturas', customer.invoices), ('pedidos de logística', customer.orders),
        ('oportunidades', customer.opportunities)) if related.exists()]
    if blockers:
        messages.error(request, f'«{customer.name}» tiene {" y ".join(blockers)}: no se puede eliminar.')
        return redirect('crm:customer_detail', pk=customer.pk)
    if credit.balance(customer):
        messages.error(request, f'«{customer.name}» tiene saldo de fiado: déjalo en cero antes de eliminarlo.')
        return redirect('crm:customer_detail', pk=customer.pk)
    name = customer.name
    customer.delete()
    messages.success(request, f'«{name}» eliminado. Sus ventas se quedan guardadas, sin su nombre.')
    return redirect('crm:customer_list')


@login_required
@tenant_required
@permission_required('pos')
@require_GET
def api_customer_search(request):
    """Los clientes que coinciden, para el buscador de la caja."""
    return JsonResponse({'customers': services.pos_matches(request.organization, request.GET.get('q', ''))})
