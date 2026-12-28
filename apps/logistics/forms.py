from django import forms

from apps.inventory.models import Warehouse

from .models import Carrier, Route, Shipment, Vehicle

INPUT = 'field'


def _date(**attrs):
    return forms.DateInput(attrs={'class': INPUT, 'type': 'date', **attrs}, format='%Y-%m-%d')


class VehicleForm(forms.ModelForm):
    class Meta:
        model = Vehicle
        fields = [
            'name', 'plate', 'type', 'status', 'capacity_kg', 'capacity_volume', 'model', 'year',
            'driver_name', 'driver_phone', 'last_maintenance_date', 'next_maintenance_date', 'notes',
        ]
        labels = {
            'name': 'Nombre',
            'plate': 'Placa',
            'type': 'Tipo',
            'status': 'Estado',
            'capacity_kg': 'Capacidad (kg)',
            'capacity_volume': 'Capacidad (m³)',
            'model': 'Modelo',
            'year': 'Año',
            'driver_name': 'Conductor',
            'driver_phone': 'Teléfono del conductor',
            'last_maintenance_date': 'Último mantenimiento',
            'next_maintenance_date': 'Próximo mantenimiento',
            'notes': 'Notas',
        }
        help_texts = {'name': '', 'plate': '', 'capacity_kg': '', 'capacity_volume': ''}
        error_messages = {
            'name': {'required': 'Escribe el nombre del vehículo.'},
            'plate': {
                'required': 'Escribe la placa.',
                'unique': 'Ya hay un vehículo con esa placa.',
            },
        }
        widgets = {
            'name': forms.TextInput(attrs={'class': INPUT, 'placeholder': 'Camioneta de reparto'}),
            'plate': forms.TextInput(attrs={'class': INPUT, 'autocapitalize': 'characters'}),
            'type': forms.Select(attrs={'class': INPUT}),
            'status': forms.Select(attrs={'class': INPUT}),
            'capacity_kg': forms.NumberInput(attrs={'class': INPUT, 'min': '0', 'step': 'any', 'inputmode': 'decimal'}),
            'capacity_volume': forms.NumberInput(attrs={'class': INPUT, 'min': '0', 'step': 'any', 'inputmode': 'decimal'}),
            'model': forms.TextInput(attrs={'class': INPUT}),
            'year': forms.NumberInput(attrs={'class': INPUT, 'min': '1950', 'max': '2100'}),
            'driver_name': forms.TextInput(attrs={'class': INPUT}),
            'driver_phone': forms.TextInput(attrs={'class': INPUT, 'type': 'tel'}),
            'last_maintenance_date': _date(),
            'next_maintenance_date': _date(),
            'notes': forms.Textarea(attrs={'class': INPUT, 'rows': 3}),
        }

    def _not_negative(self, name):
        value = self.cleaned_data.get(name)
        if value is not None and value < 0:
            raise forms.ValidationError('No puede ser negativa.')
        return value

    def clean_capacity_kg(self):
        return self._not_negative('capacity_kg')

    def clean_capacity_volume(self):
        return self._not_negative('capacity_volume')


class _Styled(forms.ModelForm):
    """Clase de campo en todo lo que no es casilla y listas solo de la propia empresa."""

    def __init__(self, *args, organization, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if not isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs['class'] = INPUT
            if isinstance(field, forms.ModelChoiceField):
                field.queryset = field.queryset.model.objects.for_org(organization)
                field.empty_label = 'Sin asignar'


class CarrierForm(_Styled):
    class Meta:
        model = Carrier
        fields = ['name', 'company_name', 'contact_name', 'phone', 'email', 'is_active']
        labels = {'name': 'Nombre', 'company_name': 'Razón social', 'contact_name': 'Contacto',
                  'phone': 'Teléfono', 'email': 'Correo', 'is_active': 'Activa'}
        help_texts = {'name': ''}


class RouteForm(_Styled):
    class Meta:
        model = Route
        fields = ['name', 'origin', 'vehicle', 'driver_name', 'driver_phone', 'description', 'is_active']
        labels = {'name': 'Nombre', 'origin': 'Almacén de salida', 'vehicle': 'Vehículo', 'driver_name': 'Conductor',
                  'driver_phone': 'Teléfono del conductor', 'description': 'Paradas y notas', 'is_active': 'Activa'}
        widgets = {'description': forms.Textarea(attrs={'rows': 3})}


class ShipmentForm(_Styled):
    class Meta:
        model = Shipment
        fields = ['recipient_name', 'shipping_phone', 'shipping_address', 'shipping_city', 'shipping_state',
                  'shipping_zip_code', 'carrier', 'route', 'vehicle', 'shipping_cost', 'estimated_delivery']
        labels = {'recipient_name': 'Recibe', 'shipping_phone': 'Teléfono', 'shipping_address': 'Dirección',
                  'shipping_city': 'Ciudad', 'shipping_state': 'Estado', 'shipping_zip_code': 'Código postal',
                  'carrier': 'Paquetería', 'route': 'Ruta', 'vehicle': 'Vehículo', 'shipping_cost': 'Costo del envío',
                  'estimated_delivery': 'Entrega estimada'}
        widgets = {'shipping_address': forms.Textarea(attrs={'rows': 2}), 'estimated_delivery': _date()}

    def clean_shipping_cost(self):
        cost = self.cleaned_data['shipping_cost']
        if cost < 0:
            raise forms.ValidationError('No puede ser negativo.')
        return cost
