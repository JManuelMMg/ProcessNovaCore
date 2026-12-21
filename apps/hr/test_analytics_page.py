"""La pantalla de análisis de recursos humanos."""
from datetime import date
from decimal import Decimal as D

from django.urls import reverse

from apps.users.testing import TenantTestCase

from .models import Employee


class HrAnalyticsPageTests(TenantTestCase):
    def hire(self, name, status='active'):
        return Employee.objects.create(
            organization=self.org, first_name=name, last_name='Pérez',
            email=f'{name.lower()}@example.test', hire_date=date(2026, 1, 5),
            salary=D('9000'), status=status,
        )

    def page(self):
        response = self.client.get(reverse('hr:hr_analytics'))
        self.assertEqual(response.status_code, 200)
        return response

    def test_without_employees_it_opens_and_says_so(self):
        self.assertContains(self.page(), 'Todavía no hay empleados')

    def test_counts_the_team_and_who_is_active(self):
        self.hire('Ana')
        self.hire('Beto', status='inactive')
        response = self.page()
        self.assertEqual(response.context['total_employees'], 2)
        self.assertEqual(response.context['active_employees'], 1)
        self.assertNotContains(response, 'Todavía no hay empleados')

    def test_names_what_it_measures(self):
        self.hire('Ana')
        html = self.page().content.decode()
        for label in ('Empleados', 'Asistencias', 'Permisos', 'Nómina'):
            self.assertIn(label, html)

    def test_a_cashier_cannot_open_it(self):
        self.client.force_login(self.make_user('cajero', 'employee'))
        response = self.client.get(reverse('hr:hr_analytics'))
        self.assertIn(response.status_code, (302, 403))
