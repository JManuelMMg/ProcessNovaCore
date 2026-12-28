import json
from datetime import date, timedelta
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase
from django.urls import reverse
from django.utils import timezone

from apps.sales.models import Sale
from apps.users.models import Branch, Membership, Organization, User, UserInvitation
from apps.users.testing import TenantTestCase

from . import plans, services
from .models import Subscription, add_months


def today():
    return timezone.localdate()


class CatalogTests(SimpleTestCase):
    def test_precios_publicados(self):
        self.assertEqual([(p.monthly, p.founder, p.yearly) for p in plans.PLANS.values()],
                         [(0, 0, 0), (299, 199, 2990), (499, 399, 4990), (899, 699, 8990)])
        self.assertEqual([p.branches for p in plans.PLANS.values()], [4, 5, 10, 20])

    def test_sumar_meses_respeta_fin_de_mes(self):
        self.assertEqual(add_months(date(2027, 1, 31), 1), date(2027, 2, 28))
        self.assertEqual(add_months(date(2027, 12, 15), 1), date(2028, 1, 15))
        self.assertEqual(add_months(date(2028, 2, 29), 12), date(2029, 2, 28))


class PlanTestCase(TenantTestCase):
    def subscribe(self, plan='tiendita', **fields):
        fields.setdefault('paid_until', today() + timedelta(days=10))
        return Subscription.objects.create(organization=self.org, plan=plan, **fields)


class StatusTests(PlanTestCase):
    def test_estados(self):
        sub = self.subscribe(paid_until=today())
        self.assertEqual(sub.status(), 'active')
        self.assertEqual(sub.status(today() + timedelta(days=7)), 'grace')
        self.assertEqual(sub.status(today() + timedelta(days=8)), 'readonly')

    def test_la_prueba_no_tiene_gracia(self):
        sub = self.subscribe(paid_until=None, trial_ends=today())
        self.assertEqual(sub.status(), 'trial')
        self.assertEqual(sub.status(today() + timedelta(days=1)), 'readonly')

    def test_cancelada_no_tiene_gracia(self):
        sub = self.subscribe(paid_until=today(), cancelled_at=today())
        self.assertEqual(sub.status(today() + timedelta(days=1)), 'readonly')

    def test_pagar_en_prueba_suma_despues_de_la_prueba(self):
        sub = services.start_trial(self.org)
        self.assertEqual(sub.trial_ends, today() + timedelta(days=13))
        services.register_payment(sub, Subscription.MONTHLY)
        self.assertEqual(sub.paid_until, add_months(sub.trial_ends + timedelta(days=1), 1) - timedelta(days=1))

    def test_precio_de_fundador_dura_doce_meses(self):
        sub = self.subscribe('negocio', founder_since=today())
        self.assertEqual(sub.price(), 399)
        sub.founder_since = add_months(today(), -12)
        self.assertEqual(sub.price(), 499)

    def test_el_fundador_que_cancela_no_recupera_el_precio(self):
        sub = self.subscribe('negocio', founder_since=today(), cancelled_at=today())
        services.register_payment(sub, Subscription.MONTHLY)
        self.assertEqual(sub.price(), 499)
        self.assertEqual(services.founder_spots_left(), 19)

    def test_solo_hay_veinte_fundadores(self):
        for n in range(20):
            org = Organization.objects.create(name=f'O{n}', rfc=f'AAA0101010{n:02d}', razon_social='x',
                                              regimen_fiscal='601')
            Subscription.objects.create(organization=org, plan='tiendita', founder_since=today())
        self.assertEqual(services.founder_spots_left(), 0)
        with self.assertRaises(ValidationError):
            self.subscribe(founder_since=today()).full_clean()


class FeatureTests(PlanTestCase):
    def assert_blocked(self, name):
        response = self.client.get(reverse(name))
        self.assertEqual((response.status_code, response.headers.get('Location')), (302, reverse('billing:plan')), name)

    def test_tiendita_no_abre_lo_de_otros_planes(self):
        self.subscribe('tiendita')
        for name in ('purchases:list', 'finance:dashboard', 'crm:customer_list', 'ai_engine:assistant',
                     'logistics:shipment_list', 'hr:employee_list'):
            self.assert_blocked(name)
        for name in ('sales:pos', 'inventory:product_list', 'sales:sale_list', 'dashboard'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_la_api_de_ia_responde_403_en_negocio(self):
        self.subscribe('negocio')
        response = self.client.post(reverse('ai_engine:api_chat'), '{}', content_type='application/json')
        self.assertEqual(response.status_code, 403)

    def test_el_menu_no_ofrece_lo_que_el_plan_no_trae(self):
        self.subscribe('tiendita')
        html = self.client.get(reverse('dashboard')).content.decode()
        self.assertNotIn(reverse('purchases:list'), html)
        self.assertIn(reverse('billing:plan'), html)

    def test_sin_suscripcion_no_hay_limites(self):
        self.assertEqual(self.client.get(reverse('purchases:list')).status_code, 200)


class ReadOnlyTests(PlanTestCase):
    def setUp(self):
        super().setUp()
        self.sub = self.subscribe('negocio', paid_until=today() - timedelta(days=8))

    def post_json(self, name, data):
        return self.client.post(reverse(name), json.dumps(data), content_type='application/json')

    def test_no_vende_pero_consulta_y_exporta(self):
        response = self.post_json('sales:api_add_to_cart', {'product_id': self.product.pk})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.json()['success'])
        self.assertEqual(self.client.get(reverse('sales:sale_list')).status_code, 200)
        self.assertEqual(self.client.get(reverse('sales:sale_list') + '?export=csv').status_code, 200)

    def test_no_crea_nada_por_formulario(self):
        response = self.client.post(reverse('inventory:category_create'), {'name': 'X'})
        self.assertRedirects(response, reverse('billing:plan'), fetch_redirect_response=False)

    def test_puede_cerrar_sesion(self):
        self.assertEqual(self.client.post(reverse('logout')).status_code, 302)
        self.assertNotIn('_auth_user_id', self.client.session)

    def sync(self, created_at):
        sale = {'offline_id': 'a1', 'branch_id': self.branch.pk, 'created_at': created_at.isoformat(),
                'items': [{'product_id': self.product.pk, 'quantity': 1}]}
        return self.post_json('sales:api_sync_offline', {'sales': [sale]}).json()['results'][0]

    def test_sincroniza_la_venta_hecha_antes_del_corte(self):
        self.assertTrue(self.sync(timezone.now() - timedelta(days=2))['success'])
        self.assertEqual(Sale.objects.count(), 1)

    def test_rechaza_la_venta_hecha_despues_del_corte(self):
        self.assertFalse(self.sync(timezone.now())['success'])
        self.assertEqual(Sale.objects.count(), 0)


class LimitTests(PlanTestCase):
    def setUp(self):
        super().setUp()
        self.sub = self.subscribe('tiendita')
        self.second = self.make_user('dos', 'employee')
        # Con el administrador, los cuatro usuarios de Tiendita.
        for username in ('cajero-a', 'cajero-b'):
            self.make_user(username, 'employee')

    def test_no_invita_a_un_quinto(self):
        self.client.post(reverse('users:user_invite'), {'email': 'x@example.test', 'role': 'employee'})
        self.assertEqual(UserInvitation.objects.count(), 0)

    def test_aceptar_con_el_equipo_lleno_no_crea_la_cuenta(self):
        invitation = UserInvitation.objects.create(organization=self.org, email='x@example.test')
        self.client.logout()
        response = self.client.post(reverse('users:accept_invite', args=[invitation.token]), {
            'username': 'tres', 'password1': 'Clave-larga-9431', 'password2': 'Clave-larga-9431',
            'accept_terms': 'on'})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(User.objects.filter(username='tres').exists())

    def test_no_reactiva_por_encima_del_limite(self):
        third = self.make_user('tres', 'employee')
        Membership.objects.filter(user=third).update(is_active=False)
        self.client.post(reverse('users:user_deactivate', args=[third.pk]))
        self.assertFalse(Membership.objects.get(user=third).is_active)

    def _fill_branches(self):
        for number in range(2, 6):
            Branch.objects.create(organization=self.org, name=f'S{number}')

    def test_tiendita_no_crea_la_sexta_sucursal(self):
        self._fill_branches()
        self.client.post(reverse('users:branch_create'), {'name': 'Otra'})
        self.assertEqual(Branch.objects.filter(organization=self.org).count(), 5)

    def test_no_reactiva_sucursal_por_encima_del_limite(self):
        self._fill_branches()
        other = Branch.objects.create(organization=self.org, name='Otra', is_active=False)
        self.client.post(reverse('users:branch_edit', args=[other.pk]), {'name': 'Otra', 'is_active': 'on'})
        other.refresh_from_db()
        self.assertFalse(other.is_active)


class AiCounterTests(PlanTestCase):
    def test_se_acaban_las_preguntas_y_vuelven_al_mes_siguiente(self):
        sub = self.subscribe('sucursales', ai_month=today().strftime('%Y-%m'), ai_used=300)
        self.assertFalse(services.use_ai_question(self.org))
        response = self.client.post(reverse('ai_engine:api_chat'), '{"message": "hola"}',
                                    content_type='application/json')
        self.assertEqual(response.status_code, 429)
        Subscription.objects.filter(pk=sub.pk).update(ai_month='2000-01')
        self.assertTrue(services.use_ai_question(self.org))
        sub.refresh_from_db()
        self.assertEqual(sub.ai_used, 1)


class MyPlanTests(PlanTestCase):
    def test_muestra_plan_uso_y_precio(self):
        self.subscribe('negocio')
        response = self.client.get(reverse('billing:plan'))
        for text in ('Negocio', '$499', 'Activa', 'Usuarios'):
            self.assertContains(response, text)

    def test_solo_el_administrador(self):
        self.client.force_login(self.make_user('caja', 'employee'))
        self.assertRedirects(self.client.get(reverse('billing:plan')), reverse('dashboard'),
                             fetch_redirect_response=False)

    def test_registrar_pago_desde_la_consola(self):
        sub = self.subscribe('negocio', paid_until=today() - timedelta(days=30))
        root = User.objects.create_superuser('root', 'root@example.test', 'x')
        self.client.force_login(root)
        self.client.post(reverse('admin:billing_subscription_changelist'),
                         {'action': 'pay_month', '_selected_action': [sub.pk]})
        sub.refresh_from_db()
        self.assertEqual(sub.status(), 'active')
