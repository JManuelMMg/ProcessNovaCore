"""Paqueterías, rutas y envíos: alta, cambio y que nada cruce de empresa."""
from django.urls import reverse

from apps.users.models import Organization
from apps.users.testing import TenantTestCase

from .models import Carrier, Order, Route, Shipment, Vehicle


class DispatchTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        self.order = Order.objects.create(organization=self.org, customer=self.customer, number='PED-1',
                                          shipping_address='Calle 1', shipping_city='Toluca', created_by=self.admin)
        self.vehicle = Vehicle.objects.create(organization=self.org, name='Moto', plate='AAA-1', driver_name='Luis')

    def stranger(self):
        return Organization.objects.create(name='Otra', rfc='XEXX010101000', razon_social='Otra SA',
                                           regimen_fiscal='601', codigo_postal='01000')

    def test_a_carrier_is_created_and_edited(self):
        self.client.post(reverse('logistics:carrier_create'), {'name': 'Estafeta', 'is_active': 'on'})
        carrier = Carrier.objects.get()
        self.assertEqual(carrier.organization, self.org)
        self.client.post(reverse('logistics:carrier_edit', args=[carrier.pk]), {'name': 'DHL'})
        carrier.refresh_from_db()
        self.assertEqual((carrier.name, carrier.is_active), ('DHL', False))
        self.assertIn('DHL', self.client.get(reverse('logistics:carrier_list')).content.decode())

    def test_a_route_takes_the_plate_and_driver_of_its_vehicle(self):
        self.client.post(reverse('logistics:route_create'), {'name': 'Centro', 'vehicle': self.vehicle.pk, 'is_active': 'on'})
        route = Route.objects.get()
        self.assertEqual((route.vehicle_plate, route.driver_name), ('AAA-1', 'Luis'))
        self.assertIn('Centro', self.client.get(reverse('logistics:route_list')).content.decode())

    def test_shipments_are_made_from_an_order_with_its_address(self):
        url = reverse('logistics:shipment_create', args=[self.order.pk])
        form = self.client.get(url).context['form']
        self.assertEqual((form.initial['shipping_address'], form.initial['recipient_name']), ('Calle 1', 'Cliente'))
        for _ in range(2):  # el número de guía no puede chocar
            response = self.client.post(url, {'vehicle': self.vehicle.pk, 'shipping_cost': '50', 'shipping_address': 'Calle 1'})
            self.assertEqual(response.status_code, 302)
        shipment = Shipment.objects.first()
        self.assertEqual((shipment.order, shipment.organization), (self.order, self.org))
        self.assertEqual(len({s.tracking_number for s in Shipment.objects.all()}), 2)
        detail = self.client.get(reverse('logistics:order_detail', args=[self.order.pk])).content.decode()
        self.assertIn(url, detail)

    def test_nothing_of_another_business_can_be_used_or_edited(self):
        other = self.stranger()
        theirs = Vehicle.objects.create(organization=other, name='Ajeno', plate='ZZZ-9')
        carrier = Carrier.objects.create(organization=other, name='Ajena')
        response = self.client.post(reverse('logistics:route_create'), {'name': 'X', 'vehicle': theirs.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Route.objects.count(), 0)
        self.assertEqual(self.client.get(reverse('logistics:carrier_edit', args=[carrier.pk])).status_code, 404)
