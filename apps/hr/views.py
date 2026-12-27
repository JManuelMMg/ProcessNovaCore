from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST
from django.db.models import Sum, Count, Avg
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_time
from django.db import transaction
from django.urls import reverse
from datetime import timedelta

from core.permissions import (
    MODULE_PERMISSIONS, ROLE_LABELS, permission_required, tenant_required,
)
from .models import Department, Employee, Attendance, LeaveRequest, Payroll
from .forms import DepartmentForm, EmployeeForm, LeaveForm, PayrollForm, PeriodForm


# Lo que se muestra en «Permisos por puesto»: nombre claro -> llave de MODULE_PERMISSIONS.
PERMISSION_ROWS = (
    ('Vender en caja', 'pos'),
    ('Ver el historial de ventas', 'sales_history'),
    ('Ver el inventario', 'inventory_view'),
    ('Dar de alta productos', 'inventory_create'),
    ('Editar el inventario', 'inventory_edit'),
    ('Compras y proveedores', 'purchases'),
    ('Clientes', 'crm'),
    ('Ver cuánto compra cada cliente', 'crm_amounts'),
    ('Finanzas', 'finance'),
    ('Logística', 'logistics'),
    ('Ver y editar expedientes', 'hr_view'),
    ('Nómina', 'hr'),
    ('Asistente IA', 'ai'),
    ('Usuarios y puestos', 'users_manage'),
    ('Sucursales', 'branches_manage'),
)


@login_required
@tenant_required
@permission_required('hr_view')
def employee_list(request):
    employees = Employee.objects.for_org(request.organization).select_related('position', 'department')
    def by(field):
        totals = (employees.exclude(status='terminated').values_list(field)
                  .order_by().annotate(n=Count('pk')).order_by('-n', field))
        return [{'label': name or 'Sin asignar', 'value': n} for name, n in totals]

    return render(request, 'hr/employee_list.html', {
        'employees': employees,
        'summary': (
            ('Expedientes', employees.count()),
            ('Activos', employees.filter(status='active').count()),
            ('En permiso', employees.filter(status='on_leave').count()),
        ),
        'by_department': by('department__name'),
        'by_position': by('position__title'),
    })


@login_required
@tenant_required
@permission_required('hr_view')
def employee_detail(request, pk):
    employee = get_object_or_404(Employee.objects.for_org(request.organization).select_related('position', 'department'), pk=pk)
    return render(request, 'hr/employee_detail.html', {'employee': employee})


@login_required
@tenant_required
@permission_required('hr_create')
def employee_create(request):
    if request.method == 'POST':
        form = EmployeeForm(request.POST, organization=request.organization)
        if form.is_valid():
            employee = form.save(commit=False)
            employee.organization = request.organization
            employee.save()
            messages.success(request, 'Empleado creado exitosamente!')
            return redirect('hr:employee_detail', pk=employee.pk)
    else:
        form = EmployeeForm(organization=request.organization)
    return render(request, 'hr/employee_form.html', {'form': form, 'editing': False})


@login_required
@tenant_required
@permission_required('hr_edit')
def employee_edit(request, pk):
    employee = get_object_or_404(Employee.objects.for_org(request.organization), pk=pk)
    if request.method == 'POST':
        form = EmployeeForm(request.POST, instance=employee, organization=request.organization)
        if form.is_valid():
            form.save()
            messages.success(request, 'Empleado actualizado exitosamente!')
            return redirect('hr:employee_detail', pk=employee.pk)
    else:
        form = EmployeeForm(instance=employee, organization=request.organization)
    return render(request, 'hr/employee_form.html', {'form': form, 'editing': True, 'employee': employee})


@login_required
@tenant_required
@permission_required('hr_view')
def permission_list(request):
    rows = [
        {
            'label': label,
            'cells': [
                {'role': name, 'allowed': role in MODULE_PERMISSIONS[key]}
                for role, name in ROLE_LABELS.items()
            ],
        }
        for label, key in PERMISSION_ROWS
    ]
    return render(request, 'hr/permissions.html', {
        'roles': ROLE_LABELS.values(), 'rows': rows, 'soon': SOON,
    })


@login_required
@tenant_required
@permission_required('hr_view')
def department_list(request):
    departments = (
        Department.objects.for_org(request.organization)
        .select_related('manager')
        .annotate(headcount=Count('employees'))
        .order_by('name')
    )
    return render(request, 'hr/department_list.html', {'departments': departments})


def _department_form(request, department=None):
    editing = department is not None
    if request.method == 'POST':
        form = DepartmentForm(request.POST, instance=department, organization=request.organization)
        if form.is_valid():
            saved = form.save(commit=False)
            saved.organization = request.organization
            saved.save()
            messages.success(request, 'Departamento guardado.')
            return redirect('hr:department_list')
    else:
        form = DepartmentForm(instance=department, organization=request.organization)
    return render(request, 'hr/department_form.html', {'form': form, 'editing': editing, 'department': department})


@login_required
@tenant_required
@permission_required('hr_create')
def department_create(request):
    return _department_form(request)


@login_required
@tenant_required
@permission_required('hr_edit')
def department_edit(request, pk):
    department = get_object_or_404(Department.objects.for_org(request.organization), pk=pk)
    return _department_form(request, department)


@login_required
@tenant_required
@permission_required('hr_view')
def hr_analytics(request):
    """HR analytics view."""
    today = timezone.localdate()
    start_month = today - timedelta(days=30)

    employees = Employee.objects.for_org(request.organization)
    total_employees = employees.count()
    active_employees = employees.filter(status='active').count()

    attendances = Attendance.objects.for_org(request.organization).filter(date__gte=start_month)
    total_attendances = attendances.count()
    late_attendances = attendances.filter(status='late').count()
    absent_attendances = attendances.filter(status='absent').count()

    leave_requests = LeaveRequest.objects.for_org(request.organization).filter(created_at__date__gte=start_month)
    total_leaves = leave_requests.count()
    pending_leaves = leave_requests.filter(status='pending').count()

    payrolls = Payroll.objects.for_org(request.organization).filter(period_end__gte=start_month)
    total_payroll = payrolls.aggregate(Sum('net_salary'))['net_salary__sum'] or 0

    return render(request, 'hr/analytics.html', {
        'total_employees': total_employees,
        'active_employees': active_employees,
        'total_attendances': total_attendances,
        'late_attendances': late_attendances,
        'absent_attendances': absent_attendances,
        'total_leaves': total_leaves,
        'pending_leaves': pending_leaves,
        'total_payroll': float(total_payroll)
    })


@login_required
@tenant_required
@permission_required('hr_view')
@require_GET
def api_hr_stats(request):
    """HR analytics API endpoint."""
    today = timezone.localdate()
    start_month = today - timedelta(days=30)

    employees = Employee.objects.for_org(request.organization)
    total_employees = employees.count()
    active_employees = employees.filter(status='active').count()

    attendances = Attendance.objects.for_org(request.organization).filter(date__gte=start_month)
    total_attendances = attendances.count()
    late_attendances = attendances.filter(status='late').count()
    absent_attendances = attendances.filter(status='absent').count()

    leave_requests = LeaveRequest.objects.for_org(request.organization).filter(created_at__date__gte=start_month)
    total_leaves = leave_requests.count()
    pending_leaves = leave_requests.filter(status='pending').count()

    payrolls = Payroll.objects.for_org(request.organization).filter(period_end__gte=start_month)
    total_payroll = payrolls.aggregate(Sum('net_salary'))['net_salary__sum'] or 0

    return JsonResponse({
        'total_employees': total_employees,
        'active_employees': active_employees,
        'total_attendances': total_attendances,
        'late_attendances': late_attendances,
        'absent_attendances': absent_attendances,
        'total_leaves': total_leaves,
        'pending_leaves': pending_leaves,
        'total_payroll': float(total_payroll)
    })


def vacation_entitlement(years):
    """Días de vacaciones por antigüedad (art. 76 LFT, reforma 2023)."""
    if years < 1:
        return 0
    if years <= 5:
        return 10 + 2 * years
    return 22 + 2 * ((years - 6) // 5)


def _anniversary(day, year):
    try:
        return day.replace(year=year)
    except ValueError:  # 29 de febrero
        return day.replace(year=year, day=28)


def _balance(employee, today):
    """(antigüedad, días que tocan, días aprobados) del año de servicio en curso."""
    start = _anniversary(employee.hire_date, today.year)
    if start > today:
        start = _anniversary(employee.hire_date, today.year - 1)
    years = max(0, start.year - employee.hire_date.year)
    taken = employee.leave_requests.filter(
        type='vacation', status='approved', start_date__gte=start,
    ).aggregate(Sum('days'))['days__sum'] or 0
    return years, vacation_entitlement(years), taken


@login_required
@tenant_required
@permission_required('hr_edit')
def attendance(request):
    today = timezone.localdate()
    source = request.POST if request.method == 'POST' else request.GET
    day = parse_date(source.get('date', '') or '') or today
    day = min(day, today)
    employees = list(Employee.objects.for_org(request.organization)
                     .exclude(status='terminated').order_by('first_name', 'last_name'))
    records = {record.employee_id: record for record in
               Attendance.objects.for_org(request.organization).filter(date=day)}
    if request.method == 'POST':
        if parse_date(request.POST.get('date', '') or '') != day:
            messages.error(request, 'No se puede registrar una fecha futura o no válida.')
            return redirect('hr:attendance')
        statuses = dict(Attendance.STATUS_CHOICES)
        with transaction.atomic():
            for employee in employees:
                status = request.POST.get(f'status_{employee.pk}')
                if status is None:
                    continue
                if status not in statuses:
                    if employee.pk in records:
                        records[employee.pk].delete()
                    continue
                record = records.get(employee.pk) or Attendance(
                    organization=request.organization, employee=employee, date=day)
                record.status = status
                record.check_in = _time(request.POST.get(f'check_in_{employee.pk}'))
                record.check_out = _time(request.POST.get(f'check_out_{employee.pk}'))
                record.save()
        messages.success(request, 'Asistencia guardada.')
        return redirect(f"{reverse('hr:attendance')}?date={day.isoformat()}")
    return render(request, 'hr/attendance.html', {
        'day': day, 'today': today, 'statuses': Attendance.STATUS_CHOICES,
        'rows': [(employee, records.get(employee.pk)) for employee in employees],
    })


def _time(value):
    try:
        return parse_time(value or '')
    except ValueError:
        return None


@login_required
@tenant_required
@permission_required('hr_edit')
def leave_list(request):
    form = LeaveForm(request.POST or None, organization=request.organization)
    if request.method == 'POST' and form.is_valid():
        leave = form.save(commit=False)
        leave.organization = request.organization
        leave.save()
        messages.success(request, 'Solicitud registrada.')
        return redirect('hr:leave_list')
    today = timezone.localdate()
    balances = []
    for employee in Employee.objects.for_org(request.organization).exclude(status='terminated').order_by('first_name'):
        years, due, taken = _balance(employee, today)
        balances.append({'employee': employee, 'years': years, 'due': due, 'taken': taken, 'left': due - taken})
    return render(request, 'hr/leave_list.html', {
        'form': form, 'balances': balances,
        'requests': LeaveRequest.objects.for_org(request.organization)
                    .select_related('employee').order_by('-start_date')[:100],
    })


@login_required
@tenant_required
@permission_required('hr_edit')
@require_POST
def leave_decide(request, pk):
    decision = request.POST.get('decision')
    allowed = {'approved': ['pending'], 'rejected': ['pending'], 'cancelled': ['pending', 'approved']}
    with transaction.atomic():
        leave = get_object_or_404(LeaveRequest.objects.for_org(request.organization).select_for_update(), pk=pk)
        if leave.status in allowed.get(decision, []):
            leave.status = decision
            if decision == 'approved':
                leave.approved_by, leave.approved_at = request.user, timezone.now()
            leave.save()
            messages.success(request, f'Solicitud: {leave.get_status_display().lower()}.')
    return redirect('hr:leave_list')


def _payable_days(start, end):
    """Un mes completo son 30 días y una quincena 15, tengan los que tengan."""
    last = (end + timedelta(days=1)).day == 1
    same_month = (start.year, start.month) == (end.year, end.month)
    if same_month and start.day == 1 and last:
        return 30
    if same_month and ((start.day == 1 and end.day == 15) or (start.day == 16 and last)):
        return 15
    return (end - start).days + 1


@login_required
@tenant_required
@permission_required('hr')
def payroll_list(request):
    organization = request.organization
    form = PeriodForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        start, end = form.cleaned_data['period_start'], form.cleaned_data['period_end']
        created = 0
        with transaction.atomic():
            # Candado de la empresa: un doble clic no debe duplicar la nómina.
            type(organization).objects.select_for_update().get(pk=organization.pk)
            employees = Employee.objects.for_org(organization).filter(status__in=['active', 'on_leave'], hire_date__lte=end)
            for employee in employees:
                if employee.payrolls.exclude(status='cancelled').filter(period_start__lte=end, period_end__gte=start).exists():
                    continue
                days = _payable_days(start, end)
                if employee.hire_date > start:
                    days = min(days, (end - employee.hire_date).days + 1)
                days -= employee.attendances.filter(date__range=(start, end), status='absent').count()
                payroll = Payroll(organization=organization, employee=employee, period_start=start,
                                  period_end=end, base_salary=employee.salary, worked_days=max(0, days))
                payroll.calculate_totals()
                created += 1
        messages.success(request, f'{created} recibo(s) generado(s).' if created
                         else 'No había recibos por generar en ese periodo.')
        return redirect('hr:payroll_list')
    return render(request, 'hr/payroll_list.html', {
        'form': form,
        'payrolls': Payroll.objects.for_org(organization).select_related('employee')
                    .order_by('-period_start', 'employee__first_name')[:200],
    })


@login_required
@tenant_required
@permission_required('hr')
def payroll_detail(request, pk):
    with transaction.atomic():
        query = Payroll.objects.for_org(request.organization).select_related('employee')
        if request.method == 'POST':
            query = query.select_for_update(of=('self',))
        payroll = get_object_or_404(query, pk=pk)
        action = request.POST.get('action')
        form = PayrollForm(instance=payroll)
        if action == 'save' and payroll.status == 'draft':
            form = PayrollForm(request.POST, instance=payroll)
            if form.is_valid():
                form.save(commit=False).calculate_totals()
                messages.success(request, 'Recibo actualizado.')
                return redirect('hr:payroll_detail', pk=pk)
        elif action:
            step = {'approve': ('draft', 'approved'), 'pay': ('approved', 'paid'),
                    'cancel': ('draft', 'cancelled')}.get(action)
            if step and payroll.status == step[0]:
                payroll.status = step[1]
                if action == 'pay':
                    payroll.payment_date = timezone.localdate()
                payroll.save()
            return redirect('hr:payroll_detail', pk=pk)
    return render(request, 'hr/payroll_detail.html', {'payroll': payroll, 'form': form})
