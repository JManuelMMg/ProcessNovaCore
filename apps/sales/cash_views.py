"""Pantallas de la caja: entradas y retiros de efectivo, y el corte."""
import re
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from core.permissions import has_permission, permission_required, tenant_required

from . import register
from .models import CashCut

MONEY = re.compile(r'\d{1,9}(\.\d{1,2})?')


def read_money(text):
    """Importe escrito a mano («1,500.50» o «$80»). None si no se entiende."""
    text = (text or '').replace('$', '').replace(' ', '')
    if re.fullmatch(r'\d{1,3}(,\d{3})+(\.\d{1,2})?', text):
        text = text.replace(',', '')
    text = text.replace(',', '.')
    return Decimal(text).quantize(Decimal('0.01')) if MONEY.fullmatch(text) else None


def _pos(view):
    return login_required(tenant_required(permission_required('pos')(view)))


@_pos
@require_GET
def cash(request):
    if not request.branch:
        messages.error(request, 'Elige una sucursal para hacer el corte.')
        return redirect('sales:pos')
    org, branch = request.organization, request.branch
    # Quien cobra cuenta el efectivo sin ver cuánto «debería» haber.
    manager = has_permission(request.user, 'sales_history')
    moves = list(register.pending(org, branch).select_related('created_by'))
    last = register.last_cut(org, branch)
    cuts = CashCut.objects.for_org(org).filter(branch=branch).select_related('created_by')
    if not manager:
        cuts = cuts.filter(created_by=request.user)
    return render(request, 'sales/cash.html', {
        'branch': branch, 'manager': manager, 'last': last,
        'summary': register.summary(moves, last.left if last else register.ZERO),
        'manual': [move for move in moves if move.kind in ('in', 'out')],
        'cuts': cuts[:30],
    })


@_pos
@require_POST
def cash_move(request):
    kind = request.POST.get('kind')
    amount = read_money(request.POST.get('amount'))
    note = ' '.join(request.POST.get('note', '').split())[:200]
    if not request.branch or kind not in ('in', 'out') or not amount or not note:
        messages.error(request, 'No se anotó: escribe el importe (mayor que cero) y el motivo.')
    else:
        register.add_move(request.organization, request.branch, kind, 'cash',
                          amount if kind == 'in' else -amount, request.user, note=note)
        messages.success(request, 'Anotado en la caja.')
    return redirect('sales:cash')


@_pos
@require_POST
def cash_close(request):
    opening = read_money(request.POST.get('opening'))
    counted = read_money(request.POST.get('counted'))
    left = read_money(request.POST.get('left') or '0')
    if not request.branch or None in (opening, counted, left):
        messages.error(request, 'No se hizo el corte: revisa los importes.')
        return redirect('sales:cash')
    if left > counted:
        messages.error(request, 'No se hizo el corte: no puedes dejar en el cajón más de lo que contaste.')
        return redirect('sales:cash')
    cut = register.close_cut(
        request.organization, request.branch, request.user, opening=opening, counted=counted,
        left=left, notes=' '.join(request.POST.get('notes', '').split())[:300])
    return redirect('sales:cut_detail', pk=cut.pk)


@_pos
@require_GET
def cut_detail(request, pk):
    cuts = CashCut.objects.for_org(request.organization).select_related('branch', 'created_by')
    if not has_permission(request.user, 'sales_history'):
        cuts = cuts.filter(created_by=request.user)
    elif request.user_role != 'admin_central' and request.branch:
        cuts = cuts.filter(branch=request.branch)
    cut = get_object_or_404(cuts, pk=pk)
    moves = list(cut.moves.select_related('sale', 'created_by'))
    return render(request, 'sales/cut_detail.html', {
        'cut': cut, 'summary': register.summary(moves, cut.opening), 'moves': moves,
    })
