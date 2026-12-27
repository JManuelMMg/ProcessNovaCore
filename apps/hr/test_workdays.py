"""Asistencia, vacaciones y nómina."""
from datetime import date, timedelta
from decimal import Decimal as D

from django.urls import reverse
from django.utils import timezone

from apps.users.testing import TenantTestCase

from .models import Attendance, Employee, LeaveRequest, Payroll
from .views import vacation_entitlement


class HRCase(TenantTestCase):
    def setUp(self):
        super().setUp()
        self.ana = Employee.objects.create(organization=self.org, first_name='Ana', last_name='Ruiz',
                                           email='ana@example.test', hire_date=date(2020, 1, 1), salary=D('12000'))


class AttendanceTests(HRCase):
    def save(self, day, **row):
        data = {'date': day.isoformat(), **{f'{key}_{self.ana.pk}': value for key, value in row.items()}}
        return self.client.post(reverse('hr:attendance'), data)

    def test_the_day_is_saved_corrected_and_cleared(self):
        today = timezone.localdate()
        self.save(today, status='present', check_in='09:00', check_out='18:00')
        self.save(today, status='late', check_in='09:30')
        record = Attendance.objects.get()
        self.assertEqual((record.status, str(record.check_in), record.check_out), ('late', '09:30:00', None))
        self.save(today, status='')
        self.assertEqual(Attendance.objects.count(), 0)

    def test_the_future_cannot_be_recorded(self):
        self.save(timezone.localdate() + timedelta(days=1), status='present')
        self.assertEqual(Attendance.objects.count(), 0)


class VacationTests(HRCase):
    def ask(self, start, end, **extra):
        return self.client.post(reverse('hr:leave_list'), {
            'employee': self.ana.pk, 'type': 'vacation', 'start_date': start, 'end_date': end,
            'reason': 'Descanso', **extra})

    def test_days_by_law(self):
        for years, days in ((0, 0), (1, 12), (2, 14), (5, 20), (6, 22), (10, 22), (11, 24)):
            self.assertEqual(vacation_entitlement(years), days, years)

    def test_a_request_skips_sundays_is_approved_and_counts(self):
        self.assertEqual(self.ask('2026-03-02', '2026-03-09').status_code, 302)  # lunes a lunes
        leave = LeaveRequest.objects.get()
        self.assertEqual((leave.days, leave.status), (7, 'pending'))
        self.client.post(reverse('hr:leave_decide', args=[leave.pk]), {'decision': 'approved'})
        leave.refresh_from_db()
        self.assertEqual((leave.status, leave.approved_by), ('approved', self.admin))

    def test_overlaps_and_backwards_dates_are_refused(self):
        self.ask('2026-03-02', '2026-03-06')
        self.assertEqual(self.ask('2026-03-06', '2026-03-10').status_code, 200)
        self.assertEqual(self.ask('2026-04-10', '2026-04-01').status_code, 200)
        self.assertEqual(LeaveRequest.objects.count(), 1)


class PayrollTests(HRCase):
    def generate(self, start='2026-03-16', end='2026-03-31'):
        return self.client.post(reverse('hr:payroll_list'), {'period_start': start, 'period_end': end})

    def test_a_fortnight_is_15_days_less_absences_and_is_made_once(self):
        Attendance.objects.create(organization=self.org, employee=self.ana, date=date(2026, 3, 17), status='absent')
        self.generate()
        self.generate()
        payroll = Payroll.objects.get()
        self.assertEqual((payroll.worked_days, payroll.net_salary), (14, D('5600.00')))

    def test_it_is_adjusted_approved_paid_and_then_frozen(self):
        self.generate()
        payroll = Payroll.objects.get()
        url = reverse('hr:payroll_detail', args=[payroll.pk])
        adjust = {'action': 'save', 'worked_days': 15, 'overtime_pay': '0', 'bonuses': '500', 'commissions': '0',
                  'allowances': '0', 'isr': '400', 'imss': '100', 'infonavit': '0', 'other_deductions': '0'}
        self.client.post(url, adjust)
        payroll.refresh_from_db()
        self.assertEqual((payroll.gross_salary, payroll.net_salary), (D('6500.00'), D('6000.00')))
        self.client.post(url, {'action': 'approve'})
        self.client.post(url, {**adjust, 'bonuses': '9000'})
        self.client.post(url, {'action': 'pay'})
        payroll.refresh_from_db()
        self.assertEqual((payroll.status, payroll.net_salary, payroll.payment_date),
                         ('paid', D('6000.00'), timezone.localdate()))

    def test_only_the_administrator_sees_pay(self):
        self.client.force_login(self.make_user('gerente', 'branch_manager'))
        self.assertNotEqual(self.client.get(reverse('hr:payroll_list')).status_code, 200)
        self.assertEqual(self.client.get(reverse('hr:attendance')).status_code, 200)
