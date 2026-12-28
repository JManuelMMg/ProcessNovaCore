from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.sales.models import CustomerLoyalty, LoyaltyProgram
from core.permissions import permission_required, tenant_required

from . import loyalty
from .models import Customer


def _view(permission):
    return lambda view: login_required(tenant_required(permission_required(permission)(view)))


@_view('crm_amounts')
def points(request):
    org = request.organization
    current = LoyaltyProgram.objects.for_org(org).first()
    if request.method == 'POST':
        value = request.POST.get('points', '')
        if not value.isdecimal() or not 1 <= int(value) <= 1000:
            messages.error(request, 'Escribe cuántos puntos se ganan por cada $100 (de 1 a 1000).')
        else:
            LoyaltyProgram.objects.update_or_create(
                pk=current.pk if current else None,
                defaults={'organization': org, 'name': 'Puntos', 'points_per_peso': int(value) / 100,
                          'is_active': bool(request.POST.get('active'))})
            messages.success(request, 'Puntos guardados.')
        return redirect('crm:points')
    rows = (CustomerLoyalty.objects.for_org(org).filter(points_balance__gt=0)
            .select_related('customer').order_by('-points_balance'))
    return render(request, 'crm/points.html', {
        'program': current, 'per_hundred': int(current.points_per_peso * 100) if current else 1,
        'rows': rows[:200],
    })


@_view('crm')
@require_POST
def redeem(request, pk):
    customer = get_object_or_404(Customer.objects.for_org(request.organization), pk=pk)
    value = request.POST.get('points', '')
    if value.isdecimal() and loyalty.redeem(customer, int(value)):
        messages.success(request, f'Se canjearon {value} puntos de {customer.name}.')
    else:
        messages.error(request, 'No se canjeó: revisa cuántos puntos tiene.')
    return redirect('crm:points')
