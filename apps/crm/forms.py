from django import forms
from .models import Customer, Lead, Interaction, Segment, Opportunity, Campaign
from .services import find_by_phone, phone_ok


class CustomerForm(forms.ModelForm):
    """Nombre, celular y segmento; correo, RFC y dirección son «más datos»."""

    class Meta:
        model = Customer
        fields = ['name', 'phone', 'segment', 'credit_limit', 'email', 'rfc', 'address']
        labels = {'name': 'Nombre', 'phone': 'Celular', 'segment': 'Segmento', 'email': 'Correo',
                  'rfc': 'RFC', 'address': 'Dirección', 'credit_limit': 'Límite de fiado'}
        widgets = {
            'name': forms.TextInput(attrs={'class': 'field min-h-12', 'autocomplete': 'off',
                                           'placeholder': 'Ej. Juana Pérez o Tienda Don Beto'}),
            'phone': forms.TextInput(attrs={'class': 'field min-h-12', 'inputmode': 'tel',
                                            'placeholder': '10 dígitos'}),
            'segment': forms.Select(attrs={'class': 'field'}),
            'credit_limit': forms.NumberInput(attrs={'class': 'field', 'step': '0.01', 'min': '0',
                                                     'placeholder': 'Sin límite'}),
            'email': forms.EmailInput(attrs={'class': 'field'}),
            'rfc': forms.TextInput(attrs={'class': 'field'}),
            'address': forms.Textarea(attrs={'class': 'field', 'rows': 2}),
        }

    def __init__(self, *args, organization=None, can_limit=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.organization = organization
        if can_limit:
            self.fields['credit_limit'].min_value = 0
        else:
            del self.fields['credit_limit']
        self.fields['segment'].queryset = (Segment.objects.for_org(organization).order_by('name')
                                           if organization else Segment.objects.none())
        self.fields['segment'].empty_label = 'Sin segmento'
        self.fields['name'].error_messages['required'] = 'Escribe el nombre para guardarlo.'

    def clean_name(self):
        name = ' '.join(self.cleaned_data['name'].split())
        if not name:
            raise forms.ValidationError('Escribe el nombre para guardarlo.')
        return name

    def clean_phone(self):
        phone = self.cleaned_data['phone'].strip()
        if not phone:
            return ''
        if not phone_ok(phone):
            raise forms.ValidationError('El celular lleva de 10 a 15 dígitos, con lada.')
        other = find_by_phone(self.organization, phone, exclude_pk=self.instance.pk) if self.organization else None
        if other:
            raise forms.ValidationError(f'Ya tienes a {other.name} con ese celular.')
        return phone

    def clean_credit_limit(self):
        limit = self.cleaned_data['credit_limit']
        if limit is not None and limit < 0:
            raise forms.ValidationError('El límite no puede ser negativo.')
        return limit

    def clean_rfc(self):
        return self.cleaned_data['rfc'].strip().upper()


class NoteForm(forms.Form):
    """Una nota en la ficha: llamada, visita o nota."""

    type = forms.ChoiceField(choices=[('call', 'Llamada'), ('visit', 'Visita'), ('note', 'Nota')])
    notes = forms.CharField(max_length=2000)


class LeadForm(forms.ModelForm):
    class Meta:
        model = Lead
        fields = [
            'name', 'email', 'phone', 'company',
            'status', 'source', 'score', 'notes', 'assigned_to'
        ]
        widgets = {
            'name': forms.TextInput(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500'}),
            'email': forms.EmailInput(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500'}),
            'phone': forms.TextInput(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500'}),
            'company': forms.TextInput(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500'}),
            'status': forms.Select(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500'}),
            'source': forms.Select(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500'}),
            'score': forms.NumberInput(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500'}),
            'notes': forms.Textarea(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500', 'rows': 3}),
            'assigned_to': forms.Select(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500'}),
        }

    def __init__(self, *args, organization=None, **kwargs):
        super().__init__(*args, **kwargs)
        if organization:
            from apps.users.models import User
            self.fields['assigned_to'].queryset = User.objects.filter(
                membership__organization=organization, membership__is_active=True,
            )


class InteractionForm(forms.ModelForm):
    class Meta:
        model = Interaction
        fields = [
            'type', 'notes', 'customer', 'lead',
            'opportunity', 'campaign'
        ]
        widgets = {
            'type': forms.Select(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500'}),
            'notes': forms.Textarea(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500', 'rows': 4}),
            'customer': forms.Select(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500'}),
            'lead': forms.Select(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500'}),
            'opportunity': forms.Select(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500'}),
            'campaign': forms.Select(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500'}),
        }

    def __init__(self, *args, organization=None, **kwargs):
        super().__init__(*args, **kwargs)
        if organization:
            self.fields['customer'].queryset = Customer.objects.for_org(organization)
            self.fields['lead'].queryset = Lead.objects.for_org(organization)
            self.fields['opportunity'].queryset = Opportunity.objects.for_org(organization)
            self.fields['campaign'].queryset = Campaign.objects.for_org(organization)


class SegmentForm(forms.ModelForm):
    class Meta:
        model = Segment
        fields = ['name', 'description']
        labels = {'name': 'Nombre', 'description': '¿Para qué lo usas?'}
        widgets = {
            'name': forms.TextInput(attrs={'class': 'field', 'placeholder': 'Ej. Restaurantes'}),
            'description': forms.TextInput(attrs={'class': 'field', 'placeholder': 'Ej. Compran diario por mayoreo'}),
        }

    def __init__(self, *args, organization=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.organization = organization
        self.fields['name'].error_messages['required'] = 'Escribe el nombre del segmento.'

    def clean_name(self):
        name = ' '.join(self.cleaned_data['name'].split())
        if not name:
            raise forms.ValidationError('Escribe el nombre del segmento.')
        if self.organization and Segment.objects.for_org(self.organization).filter(name__iexact=name).exists():
            raise forms.ValidationError('Ya tienes un segmento con ese nombre.')
        return name


class OpportunityForm(forms.ModelForm):
    class Meta:
        model = Opportunity
        fields = [
            'name', 'customer', 'lead', 'stage',
            'amount', 'probability', 'expected_close_date',
            'notes', 'assigned_to'
        ]
        widgets = {
            'name': forms.TextInput(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500'}),
            'customer': forms.Select(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500'}),
            'lead': forms.Select(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500'}),
            'stage': forms.Select(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500'}),
            'amount': forms.NumberInput(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500', 'step': '0.01'}),
            'probability': forms.NumberInput(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500'}),
            'expected_close_date': forms.DateInput(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500', 'type': 'date'}),
            'notes': forms.Textarea(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500', 'rows': 3}),
            'assigned_to': forms.Select(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500'}),
        }

    def __init__(self, *args, organization=None, **kwargs):
        super().__init__(*args, **kwargs)
        if organization:
            from apps.users.models import User
            self.fields['customer'].queryset = Customer.objects.for_org(organization)
            self.fields['lead'].queryset = Lead.objects.for_org(organization)
            self.fields['assigned_to'].queryset = User.objects.filter(
                membership__organization=organization, membership__is_active=True,
            )


class CampaignForm(forms.ModelForm):
    class Meta:
        model = Campaign
        fields = [
            'name', 'type', 'status', 'description',
            'budget', 'start_date', 'end_date', 'target_audience'
        ]
        widgets = {
            'name': forms.TextInput(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500'}),
            'type': forms.Select(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500'}),
            'status': forms.Select(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500'}),
            'description': forms.Textarea(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500', 'rows': 3}),
            'budget': forms.NumberInput(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500', 'step': '0.01'}),
            'start_date': forms.DateInput(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500', 'type': 'date'}),
            'end_date': forms.DateInput(attrs={'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500', 'type': 'date'}),
            'target_audience': forms.CheckboxSelectMultiple(),
        }

    def __init__(self, *args, organization=None, **kwargs):
        super().__init__(*args, **kwargs)
        if organization:
            self.fields['target_audience'].queryset = Segment.objects.for_org(organization)

