from django import forms
from django.db.models import Q
from django.utils import timezone

from apps.crm.models import Customer
from apps.users.models import Branch

from .models import Expense, Income

INPUT = 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-green-500'


class InvoiceFromSaleForm(forms.Form):
    customer = forms.ModelChoiceField(
        queryset=Customer.objects.none(),
        widget=forms.Select(attrs={'class': INPUT}),
        label='Cliente para facturar',
    )

    def __init__(self, *args, organization=None, **kwargs):
        super().__init__(*args, **kwargs)
        if organization:
            self.fields['customer'].queryset = Customer.objects.for_org(organization)


class MovementForm(forms.ModelForm):
    """Alta y corrección de un ingreso o un gasto."""

    class Meta:
        labels = {'amount': 'Monto', 'date': 'Fecha', 'description': 'Nota'}
        widgets = {
            'amount': forms.NumberInput(attrs={
                'class': 'field min-h-14 text-2xl font-bold', 'step': '0.01', 'min': '0.01',
                'inputmode': 'decimal', 'placeholder': '0.00'}),
            'date': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date', 'class': 'field'}),
            'branch': forms.Select(attrs={'class': 'field'}),
        }

    def __init__(self, *args, organization, restricted, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['date'].widget.attrs['max'] = timezone.localdate().isoformat()
        if restricted:
            # La sucursal la pone el servidor: no se puede elegir otra.
            del self.fields['branch']
            return
        branch = self.fields['branch']
        branch.queryset = (Branch.objects.for_org(organization)
                           .filter(Q(is_active=True) | Q(pk=self.instance.branch_id))
                           .order_by('-is_main', 'name'))
        branch.required = True
        branch.empty_label = 'Elige sucursal…'
        branch.label_from_instance = lambda item: item.name

    def clean_amount(self):
        amount = self.cleaned_data['amount']
        if amount <= 0:
            raise forms.ValidationError('El monto debe ser mayor que cero.')
        return amount

    def clean_date(self):
        date = self.cleaned_data['date']
        if date > timezone.localdate():
            raise forms.ValidationError('La fecha no puede ser futura.')
        return date


def _note(placeholder):
    return forms.TextInput(attrs={'class': 'field', 'maxlength': 200, 'placeholder': placeholder})


class ExpenseForm(MovementForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['category'].choices = [('', 'Elige categoría…'), *Expense.CATEGORY_CHOICES]

    class Meta(MovementForm.Meta):
        model = Expense
        fields = ['amount', 'category', 'date', 'branch', 'description']
        labels = {**MovementForm.Meta.labels, 'category': 'Categoría'}
        widgets = {
            **MovementForm.Meta.widgets,
            'category': forms.Select(attrs={'class': 'field'}),
            'description': _note('Ej. recibo de luz'),
        }


class IncomeForm(MovementForm):
    class Meta(MovementForm.Meta):
        model = Income
        fields = ['amount', 'type', 'date', 'branch', 'description']
        labels = {**MovementForm.Meta.labels, 'type': 'Tipo'}
        widgets = {
            **MovementForm.Meta.widgets,
            'type': forms.Select(attrs={'class': 'field'}),
            'description': _note('Ej. recargas'),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Las ventas las anota la caja sola.
        self.fields['type'].choices = [
            choice for choice in Income.INCOME_TYPE_CHOICES if choice[0] != 'sale']
