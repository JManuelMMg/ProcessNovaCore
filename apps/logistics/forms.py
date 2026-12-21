from django import forms

from .models import Vehicle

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
