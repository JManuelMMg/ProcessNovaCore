"""La meta de venta del mes, que se captura desde el Inicio."""
from decimal import Decimal

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from core.permissions import permission_required, tenant_required


class GoalForm(forms.Form):
    goal = forms.DecimalField(required=False, min_value=Decimal('1'), max_digits=12, decimal_places=2)


@login_required
@tenant_required
@permission_required('users_manage')
@require_POST
def set_sales_goal(request):
    form = GoalForm(request.POST)
    if form.is_valid():
        request.organization.monthly_sales_goal = form.cleaned_data['goal']
        request.organization.save(update_fields=['monthly_sales_goal', 'updated_at'])
        messages.success(request, 'Meta del mes guardada.' if form.cleaned_data['goal'] else 'Meta del mes quitada.')
    else:
        messages.error(request, 'Escribe la meta como un número mayor que cero.')
    return redirect('dashboard')
