from datetime import timedelta

from django import forms
from .models import Department, Employee, LeaveRequest, Payroll, Position

INPUT = 'field'


class DepartmentForm(forms.ModelForm):
    """Alta y cambio de un departamento; el responsable solo puede ser alguien de la misma empresa."""

    class Meta:
        model = Department
        fields = ['name', 'description', 'manager']
        labels = {'name': 'Nombre', 'description': 'Descripción', 'manager': 'Responsable'}
        widgets = {
            'name': forms.TextInput(attrs={'class': 'field', 'autocomplete': 'off'}),
            'description': forms.Textarea(attrs={'class': 'field', 'rows': 3}),
            'manager': forms.Select(attrs={'class': 'field'}),
        }
        error_messages = {'name': {'required': 'Escribe el nombre del departamento.'}}

    def __init__(self, *args, organization, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['manager'].queryset = Employee.objects.for_org(organization)
        self.fields['manager'].empty_label = 'Sin responsable'


class EmployeeForm(forms.ModelForm):
    class Meta:
        model = Employee
        fields = [
            'first_name', 'middle_name', 'last_name', 'email', 'personal_email',
            'phone', 'mobile_phone', 'position', 'department', 'hire_date',
            'birth_date', 'gender', 'marital_status', 'address', 'city', 'state',
            'zip_code', 'rfc', 'nss', 'curp', 'emergency_contact_name',
            'emergency_contact_phone', 'emergency_contact_relationship',
            'salary', 'payment_frequency', 'bank_name', 'bank_account', 'clabe',
            'status', 'notes'
        ]
        widgets = {
            'first_name': forms.TextInput(attrs={'class': INPUT}),
            'middle_name': forms.TextInput(attrs={'class': INPUT}),
            'last_name': forms.TextInput(attrs={'class': INPUT}),
            'email': forms.EmailInput(attrs={'class': INPUT}),
            'personal_email': forms.EmailInput(attrs={'class': INPUT}),
            'phone': forms.TextInput(attrs={'class': INPUT}),
            'mobile_phone': forms.TextInput(attrs={'class': INPUT}),
            'position': forms.Select(attrs={'class': INPUT}),
            'department': forms.Select(attrs={'class': INPUT}),
            'hire_date': forms.DateInput(attrs={'class': INPUT, 'type': 'date'}),
            'birth_date': forms.DateInput(attrs={'class': INPUT, 'type': 'date'}),
            'gender': forms.Select(attrs={'class': INPUT}),
            'marital_status': forms.Select(attrs={'class': INPUT}),
            'address': forms.Textarea(attrs={'class': INPUT, 'rows': 2}),
            'city': forms.TextInput(attrs={'class': INPUT}),
            'state': forms.TextInput(attrs={'class': INPUT}),
            'zip_code': forms.TextInput(attrs={'class': INPUT}),
            'rfc': forms.TextInput(attrs={'class': INPUT}),
            'nss': forms.TextInput(attrs={'class': INPUT}),
            'curp': forms.TextInput(attrs={'class': INPUT}),
            'emergency_contact_name': forms.TextInput(attrs={'class': INPUT}),
            'emergency_contact_phone': forms.TextInput(attrs={'class': INPUT}),
            'emergency_contact_relationship': forms.TextInput(attrs={'class': INPUT}),
            'salary': forms.NumberInput(attrs={'class': INPUT, 'step': '0.01'}),
            'payment_frequency': forms.Select(attrs={'class': INPUT}),
            'bank_name': forms.TextInput(attrs={'class': INPUT}),
            'bank_account': forms.TextInput(attrs={'class': INPUT}),
            'clabe': forms.TextInput(attrs={'class': INPUT}),
            'status': forms.Select(attrs={'class': INPUT}),
            'notes': forms.Textarea(attrs={'class': INPUT, 'rows': 3}),
        }
        labels = {'salary': 'Sueldo mensual'}

    def __init__(self, *args, organization=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.organization = organization
        # Make some fields optional
        self.fields['middle_name'].required = False
        self.fields['personal_email'].required = False
        self.fields['phone'].required = False
        self.fields['mobile_phone'].required = False
        self.fields['position'].required = False
        self.fields['department'].required = False
        self.fields['birth_date'].required = False
        self.fields['gender'].required = False
        self.fields['marital_status'].required = False
        self.fields['address'].required = False
        self.fields['city'].required = False
        self.fields['state'].required = False
        self.fields['zip_code'].required = False
        self.fields['rfc'].required = False
        self.fields['nss'].required = False
        self.fields['curp'].required = False
        self.fields['emergency_contact_name'].required = False
        self.fields['emergency_contact_phone'].required = False
        self.fields['emergency_contact_relationship'].required = False
        self.fields['bank_name'].required = False
        self.fields['bank_account'].required = False
        self.fields['clabe'].required = False
        self.fields['notes'].required = False
        # Set empty labels
        self.fields['position'].empty_label = '— Seleccionar puesto —'
        self.fields['department'].empty_label = '— Seleccionar departamento —'
        self.fields['gender'].empty_label = '— Seleccionar género —'
        self.fields['marital_status'].empty_label = '— Seleccionar estado civil —'
        # Filter position and department by organization
        if organization:
            self.fields['position'].queryset = Position.objects.for_org(organization)
            self.fields['department'].queryset = Department.objects.for_org(organization)


def _date_input():
    return forms.DateInput(attrs={'class': INPUT, 'type': 'date'}, format='%Y-%m-%d')


class LeaveForm(forms.ModelForm):
    days = forms.IntegerField(label='Días', required=False, min_value=1,
                              help_text='Vacío: se cuentan los días del periodo sin domingos.',
                              widget=forms.NumberInput(attrs={'class': INPUT}))

    class Meta:
        model = LeaveRequest
        fields = ['employee', 'type', 'start_date', 'end_date', 'days', 'reason']
        labels = {'employee': 'Empleado', 'type': 'Tipo', 'start_date': 'Del', 'end_date': 'Al', 'reason': 'Motivo'}
        widgets = {'employee': forms.Select(attrs={'class': INPUT}), 'type': forms.Select(attrs={'class': INPUT}),
                   'start_date': _date_input(), 'end_date': _date_input(),
                   'reason': forms.Textarea(attrs={'class': INPUT, 'rows': 2})}

    def __init__(self, *args, organization, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['employee'].queryset = Employee.objects.for_org(organization).exclude(status='terminated')

    def clean(self):
        data = super().clean()
        start, end = data.get('start_date'), data.get('end_date')
        if not (start and end):
            return data
        if end < start:
            self.add_error('end_date', 'No puede ser antes del inicio.')
            return data
        if (end - start).days > 366:
            self.add_error('end_date', 'El periodo no puede pasar de un año.')
            return data
        if not data.get('days'):
            data['days'] = sum((start + timedelta(days=n)).weekday() != 6 for n in range((end - start).days + 1)) or 1
        employee = data.get('employee')
        if employee and employee.leave_requests.filter(
                status__in=['pending', 'approved'], start_date__lte=end, end_date__gte=start).exists():
            raise forms.ValidationError('Ya hay una solicitud en esas fechas.')
        return data


class PeriodForm(forms.Form):
    period_start = forms.DateField(label='Del', widget=_date_input())
    period_end = forms.DateField(label='Al', widget=_date_input())

    def clean(self):
        data = super().clean()
        start, end = data.get('period_start'), data.get('period_end')
        if start and end and not 0 <= (end - start).days <= 31:
            raise forms.ValidationError('El periodo va de un día a un mes.')
        return data


class PayrollForm(forms.ModelForm):
    class Meta:
        model = Payroll
        fields = ['worked_days', 'overtime_pay', 'bonuses', 'commissions', 'allowances',
                  'isr', 'imss', 'infonavit', 'other_deductions']
        labels = {'worked_days': 'Días pagados', 'overtime_pay': 'Horas extra', 'bonuses': 'Bonos',
                  'commissions': 'Comisiones', 'allowances': 'Apoyos y vales', 'isr': 'ISR', 'imss': 'IMSS',
                  'infonavit': 'Infonavit', 'other_deductions': 'Otros descuentos'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({'class': INPUT, 'min': '0'})

    def clean(self):
        data = super().clean()
        for name, value in data.items():
            if value is not None and value < 0:
                self.add_error(name, 'No puede ser negativo.')
        if (data.get('worked_days') or 0) > 31:
            self.add_error('worked_days', 'No más de 31.')
        return data
