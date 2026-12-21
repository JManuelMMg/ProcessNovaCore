"""Departamentos: ver los que hay, crear uno y corregirlo."""
from datetime import date
from decimal import Decimal as D

from django.urls import reverse

from apps.users.models import Organization
from apps.users.testing import TenantTestCase

from .models import Department, Employee

OLD_LOOK = ('shadow-md', 'text-gray-800', 'bg-brand-600', 'rounded-xl', 'Módulo en desarrollo')


class DepartmentCase(TenantTestCase):
    def hire(self, name, department=None):
        return Employee.objects.create(
            organization=self.org, first_name=name, last_name='Pérez', email=f'{name.lower()}@example.test',
            hire_date=date(2026, 1, 5), salary=D('9000'), department=department,
        )

    def department(self, name='Ventas', **extra):
        return Department.objects.create(organization=self.org, name=name, **extra)

    def other_org_department(self):
        other = Organization.objects.create(
            name='Otra', rfc='XEXX010101000', razon_social='Otra SA', regimen_fiscal='601', codigo_postal='01000',
        )
        return Department.objects.create(organization=other, name='Ajeno')

    def main(self, name='department_list', *args):
        response = self.client.get(reverse(f'hr:{name}', args=args))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        return ' '.join(html[html.index('<main'):html.index('</main>')].split())


class ListTests(DepartmentCase):
    def test_without_departments_it_says_so_and_offers_to_create_one(self):
        main = self.main()
        self.assertIn('Todavía no hay departamentos', main)
        self.assertIn(reverse('hr:department_create'), main)

    def test_it_no_longer_looks_like_the_stub_or_the_old_screen(self):
        self.department()
        main = self.main()
        for mark in OLD_LOOK:
            self.assertNotIn(mark, main, mark)
        self.assertIn('class="tabla"', main)
        self.assertEqual(main.count('<h1'), 1)

    def test_lists_each_department_with_its_people_and_manager(self):
        chief = self.hire('Ana')
        sales = self.department(manager=chief)
        self.hire('Beto', department=sales)
        self.hire('Carla', department=sales)
        main = self.main()
        self.assertIn('Ventas', main)
        self.assertIn('Ana Pérez', main)
        self.assertEqual(self.client.get(reverse('hr:department_list')).context['departments'][0].headcount, 2)

    def test_only_this_companys_departments_show(self):
        self.other_org_department()
        self.assertNotIn('Ajeno', self.main())

    def test_each_row_leads_to_its_edit_screen(self):
        department = self.department()
        self.assertIn(reverse('hr:department_edit', args=[department.pk]), self.main())

    def test_a_cashier_cannot_open_it(self):
        self.client.force_login(self.make_user('cajero', 'employee'))
        self.assertIn(self.client.get(reverse('hr:department_list')).status_code, (302, 403))

    def test_the_employee_list_leads_here_and_to_the_analysis(self):
        main = self.main('employee_list')
        self.assertIn(reverse('hr:department_list'), main)
        self.assertIn(reverse('hr:hr_analytics'), main)


class FormTests(DepartmentCase):
    def test_creates_one_in_the_users_company(self):
        response = self.client.post(reverse('hr:department_create'), {'name': 'Almacén', 'description': 'Bodega'})
        self.assertRedirects(response, reverse('hr:department_list'))
        self.assertEqual(Department.objects.get(name='Almacén').organization, self.org)

    def test_a_blank_name_is_refused_and_nothing_is_created(self):
        response = self.client.post(reverse('hr:department_create'), {'name': '  '})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'role="alert"')
        self.assertEqual(Department.objects.count(), 0)

    def test_the_manager_can_only_be_someone_from_this_company(self):
        self.hire('Ana')
        other = Organization.objects.create(
            name='Otra', rfc='XEXX010101000', razon_social='Otra SA', regimen_fiscal='601', codigo_postal='01000',
        )
        stranger = Employee.objects.create(
            organization=other, first_name='Ajeno', last_name='X', email='ajeno@example.test',
            hire_date=date(2026, 1, 5), salary=D('1'),
        )
        response = self.client.post(reverse('hr:department_create'), {'name': 'Caja', 'manager': stranger.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Department.objects.count(), 0)

    def test_edits_the_name(self):
        department = self.department()
        response = self.client.post(reverse('hr:department_edit', args=[department.pk]), {'name': 'Ventas y caja'})
        self.assertRedirects(response, reverse('hr:department_list'))
        department.refresh_from_db()
        self.assertEqual(department.name, 'Ventas y caja')

    def test_another_companys_department_is_not_found(self):
        stranger = self.other_org_department()
        self.assertEqual(self.client.get(reverse('hr:department_edit', args=[stranger.pk])).status_code, 404)
        self.assertEqual(
            self.client.post(reverse('hr:department_edit', args=[stranger.pk]), {'name': 'Mío'}).status_code, 404,
        )
        stranger.refresh_from_db()
        self.assertEqual(stranger.name, 'Ajeno')

    def test_the_forms_use_the_new_look(self):
        department = self.department()
        for url in (reverse('hr:department_create'), reverse('hr:department_edit', args=[department.pk])):
            main = ' '.join(self.client.get(url).content.decode().split())
            main = main[main.index('<main'):main.index('</main>')]
            self.assertIn('class="field"', main)
            for mark in OLD_LOOK:
                self.assertNotIn(mark, main, mark)

    def test_a_cashier_cannot_create(self):
        self.client.force_login(self.make_user('cajero', 'employee'))
        self.client.post(reverse('hr:department_create'), {'name': 'Intruso'})
        self.assertEqual(Department.objects.count(), 0)
