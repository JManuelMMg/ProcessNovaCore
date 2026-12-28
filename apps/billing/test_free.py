from datetime import timedelta

from django.urls import reverse

from apps.users.models import Branch

from . import services
from .tests import PlanTestCase, today


class PlanGratisTests(PlanTestCase):
    def test_al_vencer_puede_pasar_a_gratis_y_vuelve_a_registrar(self):
        sub = self.subscribe('negocio', paid_until=today() - timedelta(days=30))
        self.assertEqual(sub.status(), 'readonly')
        self.client.force_login(self.admin)
        self.client.post(reverse('billing:free'))
        sub.refresh_from_db()
        self.assertEqual((sub.plan, sub.status(), sub.branch_limit()), ('gratis', 'active', 4))
        self.assertTrue(services.can_change_to(sub, 'tiendita'))

    def test_no_se_pasa_con_lo_pagado_vigente(self):
        sub = self.subscribe('negocio')
        self.assertTrue(services.use_free_plan(self.org))
        sub.refresh_from_db()
        self.assertEqual(sub.plan, 'negocio')

    def test_no_se_pasa_con_sucursales_de_mas(self):
        self.subscribe('negocio', paid_until=today() - timedelta(days=30))
        for number in range(5):
            Branch.objects.create(organization=self.org, name=f'S{number}')
        self.assertTrue(services.use_free_plan(self.org))

    def test_la_prueba_da_cinco_sucursales(self):
        self.assertEqual(services.start_trial(self.org).branch_limit(), 5)

    def test_gratis_no_se_cobra(self):
        self.subscribe('negocio', paid_until=today() - timedelta(days=30))
        self.client.force_login(self.admin)
        self.client.post(reverse('billing:pay'), {'plan': 'gratis', 'period': 'monthly'})
        self.assertFalse(self.org.planpayment_set.exists())
