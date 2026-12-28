from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from apps.users.models import Organization
from apps.users.testing import TenantTestCase

from . import pey, services
from .models import PlanPayment, Subscription

URL = 'https://pay.pey.mx/L1'


@override_settings(PEY_API_KEY='k', PEY_WEBHOOK_SECRET='whsec_x', PUBLIC_BASE_URL='https://x.test')
class PlanScreenTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(pey, 'create_link', return_value=('L1', URL))
        self.create_link = patcher.start()
        self.addCleanup(patcher.stop)

    def pay(self, plan='negocio'):
        return self.client.post(reverse('billing:pay'), {'plan': plan}, follow=True)

    def test_only_central_admin_sees_the_screen(self):
        for role in ('employee', 'branch_manager'):
            self.client.force_login(self.make_user(role, role))
            self.assertEqual(self.client.get(reverse('billing:plan')).status_code, 302)
            self.pay()
        self.assertFalse(PlanPayment.objects.exists())

    def test_shows_prices_with_iva_and_contact(self):
        response = self.client.get(reverse('billing:plan'))
        for text in ('$199', '$399', '$699', '$6,990', 'IVA incluido', 'contactoisfaj@gmail.com',
                     reverse('users:subscription')):
            self.assertContains(response, text)

    def test_subscription_page_links_here(self):
        self.assertContains(self.client.get(reverse('users:subscription')), reverse('billing:plan'))

    def test_pay_creates_link_and_shows_plain_anchor(self):
        response = self.pay()
        payment = PlanPayment.objects.get()
        self.assertEqual(response.redirect_chain[-1][0], f'/plan/?pago={payment.pk}')
        self.assertContains(response, f'href="{URL}"')
        self.assertContains(response, 'Ir a pagar')
        self.create_link.assert_called_once_with(
            Decimal('399'), f'https://x.test/plan/?pago={payment.pk}', 'https://x.test/plan/', str(payment.pk))
        self.assertEqual((payment.link_id, payment.created_by), ('L1', self.admin))

    def test_double_submit_reuses_the_pending_link(self):
        self.pay()
        self.pay()
        self.assertEqual(PlanPayment.objects.count(), 1)
        self.create_link.assert_called_once()

    def test_pey_failure_leaves_nothing_pending(self):
        self.create_link.side_effect = pey.PeyError('sin red')
        with self.assertLogs('apps.billing.views', 'WARNING'):
            response = self.pay()
        self.assertContains(response, 'No se pudo crear el link de pago. Intenta de nuevo.')
        self.assertFalse(PlanPayment.objects.exists())

    def test_unknown_plan_is_rejected(self):
        self.pay('empresarial')
        self.assertFalse(PlanPayment.objects.exists())

    def test_returning_does_not_activate(self):
        self.pay()
        payment = PlanPayment.objects.get()
        with mock.patch.object(pey, 'get_link') as get_link:
            response = self.client.get(reverse('billing:plan'), {'pago': payment.pk})
            self.assertEqual(self.client.get(reverse('billing:plan'), {'pago': 'abc'}).status_code, 200)
        self.assertContains(response, 'Esperando confirmación')
        get_link.assert_not_called()
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'pending')

    def test_check_confirms_and_other_business_is_404(self):
        self.pay()
        payment = PlanPayment.objects.get()
        other = Organization.objects.create(name='Otra', rfc='XBXX010101000', razon_social='O',
                                            regimen_fiscal='601', codigo_postal='01000')
        foreign = PlanPayment.objects.create(organization=other, plan='negocio', amount=1, link_id='F')
        with mock.patch.object(pey, 'get_link', return_value={'status': 'PAID', 'amount': 399}):
            self.assertEqual(self.client.post(reverse('billing:check', args=[foreign.pk])).status_code, 404)
            response = self.client.post(reverse('billing:check', args=[payment.pk]), follow=True)
        self.assertContains(response, 'cubierto hasta')
        foreign.refresh_from_db()
        self.assertEqual(foreign.status, 'pending')

    def test_without_webhook_secret_nobody_can_be_charged(self):
        with override_settings(PEY_WEBHOOK_SECRET=''):
            self.assertNotContains(self.client.get(reverse('billing:plan')), 'Pagar un mes')
            self.pay()
        self.assertFalse(PlanPayment.objects.exists())

    def test_first_payment_charges_the_founder_price(self):
        self.assertContains(self.client.get(reverse('billing:plan')), 'Precio de fundador')
        self.pay()
        self.assertEqual(PlanPayment.objects.get().amount, Decimal('399'))

    def test_without_founder_spots_charges_list_price_monthly_or_yearly(self):
        self.create_link.side_effect = [('L1', URL), ('L2', URL)]
        with mock.patch.object(services, 'founder_spots_left', return_value=0):
            self.pay()
            self.client.post(reverse('billing:pay'), {'plan': 'sucursales', 'period': 'yearly'})
        self.assertEqual(sorted(PlanPayment.objects.values_list('amount', 'period')),
                         [(Decimal('499'), 'monthly'), (Decimal('8990'), 'yearly')])

    def test_extra_branches_are_charged_only_on_sucursales(self):
        self.create_link.side_effect = [('L1', URL), ('L2', URL)]
        Subscription.objects.create(organization=self.org, plan='sucursales', extra_branches=2,
                                    paid_until=timezone.localdate() - timedelta(days=60))
        self.pay('sucursales')
        self.pay('tiendita')
        self.assertEqual(dict(PlanPayment.objects.values_list('plan', 'amount')),
                         {'sucursales': Decimal('1297'), 'tiendita': Decimal('299')})

    def test_cannot_change_plan_while_a_period_is_paid(self):
        Subscription.objects.create(organization=self.org, plan='negocio',
                                    paid_until=timezone.localdate() + timedelta(days=10))
        response = self.pay('tiendita')
        self.assertContains(response, 'Para cambiar de plan antes de que termine lo pagado')
        self.assertFalse(PlanPayment.objects.exists())
        self.pay('negocio')
        self.assertEqual(PlanPayment.objects.get().amount, Decimal('499'))

    def test_expired_account_can_still_pay_and_check(self):
        Subscription.objects.create(organization=self.org, plan='negocio',
                                    paid_until=timezone.localdate() - timedelta(days=30))
        self.pay()
        payment = PlanPayment.objects.get()
        with mock.patch.object(pey, 'get_link', return_value={'status': 'PAID', 'amount': float(payment.amount)}):
            self.client.post(reverse('billing:check', args=[payment.pk]))
        self.assertEqual(Subscription.objects.get().status(), 'active')

    def test_cancelling_removes_grace_and_founder_price(self):
        sub = Subscription.objects.create(organization=self.org, plan='negocio',
                                          founder_since=timezone.localdate(),
                                          paid_until=timezone.localdate() - timedelta(days=1))
        self.assertEqual(sub.status(), 'grace')
        self.client.post(reverse('users:subscription'), {'confirmar': '1'})
        sub.refresh_from_db()
        self.assertEqual((sub.status(), sub.monthly_price()), ('readonly', 499))

    def test_only_the_superuser_can_make_the_one_peso_test_charge(self):
        self.assertNotContains(self.client.get(reverse('billing:plan')), 'Cobro de prueba de $1')
        self.pay('prueba')
        self.assertFalse(PlanPayment.objects.exists())
        self.admin.is_superuser = True
        self.admin.save()
        self.assertContains(self.client.get(reverse('billing:plan')), 'Cobro de prueba de $1')
        self.pay('prueba')
        payment = PlanPayment.objects.get()
        self.assertEqual((payment.plan, payment.amount), ('prueba', Decimal('1')))

    def test_without_api_key_no_pay_button(self):
        with override_settings(PEY_API_KEY=''):
            self.assertNotContains(self.client.get(reverse('billing:plan')), 'Pagar un mes')
            self.pay()
        self.assertFalse(PlanPayment.objects.exists())
