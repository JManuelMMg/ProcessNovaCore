from datetime import timedelta
from decimal import Decimal

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.users.models import Membership, Organization, User

from . import access
from .models import PlanPayment


@override_settings(PEY_API_KEY='k', PEY_WEBHOOK_SECRET='s', PUBLIC_BASE_URL='https://x.test')
class AccessTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.org = Organization.objects.create(name='A', rfc='AAA010101AAA', razon_social='A',
                                               regimen_fiscal='601')
        self.admin = User.objects.create_user('jefa', password='x')
        Membership.objects.create(user=self.admin, organization=self.org, role='admin_central')
        self.client.force_login(self.admin)

    def _expire(self):
        self.org.trial_ends = self.today - timedelta(days=1)
        self.org.save()

    def _pay(self, plan):
        PlanPayment.objects.create(organization=self.org, plan=plan, amount=Decimal('1'), status='paid',
                                   period_start=self.today, period_end=self.today + timedelta(days=30))

    def test_un_negocio_anterior_no_tiene_limites(self):
        self.assertEqual(access.level(self.org), 'full')

    def test_vencido_va_a_mi_plan_pero_puede_cancelar_y_sincronizar(self):
        self._expire()
        self.assertRedirects(self.client.get(reverse('sales:pos')), reverse('billing:plan'),
                             fetch_redirect_response=False)
        self.assertRedirects(self.client.get(reverse('dashboard')), reverse('billing:plan'),
                             fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse('billing:plan')).status_code, 200)
        self.assertEqual(self.client.get(reverse('users:subscription')).status_code, 200)
        self.assertNotEqual(self.client.post(reverse('sales:api_sync_offline'), '{}',
                                             content_type='application/json').status_code, 402)

    def test_la_api_vencida_contesta_402(self):
        self._expire()
        self.assertEqual(self.client.get(reverse('sales:api_get_cart')).status_code, 402)

    def test_sin_cobro_en_linea_no_se_bloquea(self):
        self._expire()
        with override_settings(PEY_API_KEY=''):
            self.assertEqual(access.level(self.org), 'full')

    def test_basico_no_entra_a_recursos_humanos(self):
        self._expire()
        self._pay('basico')
        self.assertEqual(self.client.get(reverse('sales:pos')).status_code, 200)
        self.assertEqual(self.client.get(reverse('hr:employee_list')).status_code, 302)

    def test_profesional_entra_a_todo(self):
        self._expire()
        self._pay('profesional')
        self.assertEqual(self.client.get(reverse('hr:employee_list')).status_code, 200)

    def test_el_cobro_de_prueba_no_da_acceso(self):
        self._expire()
        self._pay('prueba')
        self.assertEqual(access.level(self.org), 'expired')

    def test_basico_tope_de_cinco_usuarios(self):
        self._expire()
        self._pay('basico')
        for i in range(4):
            Membership.objects.create(user=User.objects.create_user(f'u{i}', password='x'),
                                      organization=self.org, role='employee')
        self.assertFalse(access.has_free_seat(self.org))
