"""Formularios de Compras."""
import re

from django import forms

from .models import Supplier

NEW_SUPPLIER = 'new'


class PurchaseForm(forms.Form):
    """El encabezado de una compra; los renglones llegan en `lines` (ver purchasing.read_lines)."""

    supplier = forms.ChoiceField(
        label='Proveedor', widget=forms.Select(attrs={'class': 'field'}),
        error_messages={'required': 'Elige el proveedor.', 'invalid_choice': 'Elige el proveedor.'})
    new_supplier = forms.CharField(
        label='Nombre del proveedor', required=False, max_length=255,
        widget=forms.TextInput(attrs={'class': 'field'}))
    branch = forms.ModelChoiceField(
        queryset=None, label='Llega a', empty_label=None,
        widget=forms.Select(attrs={'class': 'field'}),
        error_messages={'required': 'Elige la sucursal.',
                        'invalid_choice': 'Elige la sucursal.'})
    date = forms.DateField(
        label='Fecha', widget=forms.DateInput(format='%Y-%m-%d',
                                              attrs={'type': 'date', 'class': 'field'}),
        error_messages={'required': 'Pon la fecha.', 'invalid': 'Revisa la fecha.'})
    notes = forms.CharField(
        label='Nota o folio', required=False, max_length=200,
        widget=forms.TextInput(attrs={'class': 'field', 'placeholder': 'Ej. 4471'}))
    paid = forms.ChoiceField(
        choices=[('yes', 'Sí, ya la pagué'), ('no', 'No, la debo')],
        error_messages={'required': 'Di si ya la pagaste.',
                        'invalid_choice': 'Di si ya la pagaste.'})
    client_key = forms.CharField(required=False, max_length=36)
    lines = forms.CharField(required=False)

    def __init__(self, *args, suppliers, branches, restricted, today, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['supplier'].choices = [
            ('', 'Elige proveedor…'),
            *[(str(supplier.pk), supplier.name) for supplier in suppliers],
            (NEW_SUPPLIER, '+ Proveedor nuevo'),
        ]
        self.fields['date'].widget.attrs['max'] = today.isoformat()
        self.today = today
        if restricted:
            # La sucursal la pone el servidor: no se puede elegir otra.
            del self.fields['branch']
        else:
            self.fields['branch'].queryset = branches
            self.fields['branch'].label_from_instance = lambda item: item.name

    def clean_date(self):
        date = self.cleaned_data['date']
        if date > self.today:
            raise forms.ValidationError('La fecha no puede ser futura.')
        if date.year < 2000:
            raise forms.ValidationError('Revisa la fecha.')
        return date

    def clean(self):
        data = super().clean()
        if data.get('supplier') == NEW_SUPPLIER and not data.get('new_supplier'):
            self.add_error('new_supplier', 'Escribe el nombre del proveedor.')
        return data


class SupplierForm(forms.ModelForm):
    """Lo poco que hace falta para pedirle y pagarle a un proveedor."""

    class Meta:
        model = Supplier
        fields = ['name', 'contact_name', 'mobile', 'payment_terms']
        labels = {
            'name': 'Nombre', 'contact_name': '¿Con quién hablas?', 'mobile': 'WhatsApp',
            'payment_terms': '¿Cómo le pagas?',
        }
        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'field', 'placeholder': 'Ej. Refrescos del Norte'}),
            'contact_name': forms.TextInput(attrs={'class': 'field'}),
            'mobile': forms.TextInput(attrs={
                'class': 'field', 'inputmode': 'tel', 'placeholder': '10 dígitos'}),
            'payment_terms': forms.TextInput(attrs={
                'class': 'field', 'placeholder': 'Ej. a 8 días'}),
        }
        error_messages = {'name': {'required': 'Escribe el nombre.'}}

    def __init__(self, *args, organization, **kwargs):
        super().__init__(*args, **kwargs)
        self.organization = organization

    def clean_name(self):
        name = self.cleaned_data['name']
        others = (Supplier.objects.for_org(self.organization)
                  .filter(is_active=True, name__iexact=name).exclude(pk=self.instance.pk))
        if others.exists():
            raise forms.ValidationError('Ya tienes un proveedor con ese nombre.')
        return name

    def clean_mobile(self):
        number = self.cleaned_data['mobile']
        if number and not (re.fullmatch(r'[0-9+() .\-]+', number)
                           and 10 <= len(re.sub(r'[^0-9]', '', number)) <= 13):
            raise forms.ValidationError('Escribe los 10 dígitos del WhatsApp.')
        return number
