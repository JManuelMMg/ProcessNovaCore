"""Vehículos y análisis de logística: alta, ficha, edición, lista y resumen."""
from decimal import Decimal as D

from django.urls import reverse

from apps.users.models import Organization
from apps.users.testing import TenantTestCase

from .models import Order, Vehicle


class VehiclePageTests(TenantTestCase):
    def data(self, **changes):
        data = {
            'name': 'Camioneta 1', 'plate': 'ABC-123', 'type': 'van', 'status': 'available',
            'capacity_kg': '800', 'capacity_volume': '', 'model': 'NP300', 'year': '2021',
            'driver_name': 'Luis', 'driver_phone': '', 'last_maintenance_date': '',
            'next_maintenance_date': '', 'notes': '',
        }
        data.update(changes)
        return data

    def make_vehicle(self, **changes):
        values = {'organization': self.org, 'name': 'Camioneta 1', 'plate': 'ABC-123'}
        values.update(changes)
        return Vehicle.objects.create(**values)

    def test_new_vehicle_form_opens_with_its_fields(self):
        response = self.client.get(reverse('logistics:vehicle_create'))
        self.assertEqual(response.status_code, 200)
        for field in ('name', 'plate', 'type', 'status', 'driver_name'):
            self.assertContains(response, f'name="{field}"')

    def test_creating_lands_on_the_vehicle_sheet_with_its_data(self):
        response = self.client.post(reverse('logistics:vehicle_create'), self.data(), follow=True)
        self.assertEqual(response.status_code, 200)
        vehicle = Vehicle.objects.get()
        self.assertEqual((vehicle.organization, vehicle.capacity_kg), (self.org, D('800')))
        self.assertEqual(response.redirect_chain[-1][0], reverse('logistics:vehicle_detail', args=[vehicle.pk]))
        self.assertContains(response, 'Camioneta 1')
        self.assertContains(response, 'ABC-123')
        self.assertContains(response, 'Disponible')

    def test_a_blank_name_shows_the_error_and_saves_nothing(self):
        response = self.client.post(reverse('logistics:vehicle_create'), self.data(name=''))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'role="alert"')
        self.assertEqual(Vehicle.objects.count(), 0)

    def test_a_repeated_plate_shows_the_error_instead_of_failing(self):
        self.make_vehicle()
        response = self.client.post(reverse('logistics:vehicle_create'), self.data(name='Otra'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'role="alert"')
        self.assertEqual(Vehicle.objects.count(), 1)

    def test_a_status_that_does_not_exist_is_refused(self):
        response = self.client.post(reverse('logistics:vehicle_create'), self.data(status='volando'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Vehicle.objects.count(), 0)

    def test_a_negative_capacity_is_refused(self):
        response = self.client.post(reverse('logistics:vehicle_create'), self.data(capacity_kg='-5'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No puede ser negativa.')
        self.assertEqual(Vehicle.objects.count(), 0)

    def test_edit_form_comes_filled_in(self):
        vehicle = self.make_vehicle(driver_name='Luis')
        response = self.client.get(reverse('logistics:vehicle_edit', args=[vehicle.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'value="Camioneta 1"')
        self.assertContains(response, 'value="Luis"')

    def test_editing_keeps_its_own_plate_and_updates_the_rest(self):
        vehicle = self.make_vehicle()
        response = self.client.post(
            reverse('logistics:vehicle_edit', args=[vehicle.pk]),
            self.data(name='Camioneta grande', status='maintenance'),
        )
        self.assertRedirects(response, reverse('logistics:vehicle_detail', args=[vehicle.pk]))
        vehicle.refresh_from_db()
        self.assertEqual((vehicle.name, vehicle.status), ('Camioneta grande', 'maintenance'))

    def test_another_companys_vehicle_is_not_found(self):
        other = Organization.objects.create(
            name='Otra', rfc='XAXX010101001', razon_social='Otra SA', regimen_fiscal='601', codigo_postal='01000',
        )
        vehicle = Vehicle.objects.create(organization=other, name='Ajena', plate='ZZZ-999')
        for name in ('vehicle_detail', 'vehicle_edit'):
            response = self.client.get(reverse(f'logistics:{name}', args=[vehicle.pk]))
            self.assertEqual(response.status_code, 404, name)

    def test_the_list_shows_the_vehicles_and_a_way_to_add_one(self):
        self.make_vehicle()
        response = self.client.get(reverse('logistics:vehicle_list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'ABC-123')
        self.assertContains(response, reverse('logistics:vehicle_create'))

    def test_the_empty_list_invites_to_add_the_first(self):
        response = self.client.get(reverse('logistics:vehicle_list'))
        self.assertContains(response, 'Todavía no hay vehículos')


class LogisticsAnalyticsPageTests(TenantTestCase):
    def page(self):
        response = self.client.get(reverse('logistics:logistics_analytics'))
        self.assertEqual(response.status_code, 200)
        return response

    def test_without_movement_it_opens_and_says_so(self):
        self.assertContains(self.page(), 'Todavía no hay pedidos ni envíos')

    def test_counts_pending_orders(self):
        Order.objects.create(organization=self.org, customer=self.customer, number='ORD-1')
        response = self.page()
        self.assertEqual(response.context['pending_orders'], 1)
        self.assertNotContains(response, 'Todavía no hay pedidos ni envíos')

    def test_names_what_it_measures(self):
        html = self.page().content.decode()
        for label in ('Pedidos', 'Envíos', 'Entregados', 'Costo de envíos'):
            self.assertIn(label, html)

