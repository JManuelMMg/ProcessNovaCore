from decimal import Decimal
from unittest import mock

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from apps.users.models import Organization
from apps.users.testing import TenantTestCase

from . import pey
from .models import PlanPayment, add_month

URL = 'https://pay.pey.mx/L1'


@override_settings(PEY_API_KEY='k', PEY_WEBHOOK_SECRET='whsec_x', PUBLIC_BASE_URL='https://x.test')
class PlanScreenTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(pey, 'create_link', return_value=('L1', URL))
        self.create_link = patcher.start()
        self.addCleanup(patcher.stop)

    def pay(self, plan='basico'):
        return self.client.post(reverse('billing:pay'), {'plan': plan}, follow=True)

    def test_only_central_admin_sees_the_screen(self):
        for role in ('employee', 'branch_manager'):
            self.client.force_login(self.make_user(role, role))
            self.assertEqual(self.client.get(reverse('billing:plan')).status_code, 302)
            self.pay()
        self.assertFalse(PlanPayment.objects.exists())

    def test_shows_prices_with_iva_and_contact(self):
        response = self.client.get(reverse('billing:plan'))
        for text in ('$949', '$1,499', 'IVA incluido', 'contactoisfaj@gmail.com', 'Sin periodo pagado',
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
            Decimal('949'), f'https://x.test/plan/?pago={payment.pk}', 'https://x.test/plan/', str(payment.pk))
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
        foreign = PlanPayment.objects.create(organization=other, plan='basico', amount=1, link_id='F')
        with mock.patch.object(pey, 'get_link', return_value={'status': 'PAID', 'amount': 949}):
            self.assertEqual(self.client.post(reverse('billing:check', args=[foreign.pk])).status_code, 404)
            response = self.client.post(reverse('billing:check', args=[payment.pk]), follow=True)
        self.assertContains(response, 'Pagado hasta')
        foreign.refresh_from_db()
        self.assertEqual(foreign.status, 'pending')

    def test_without_webhook_secret_nobody_can_be_charged(self):
        with override_settings(PEY_WEBHOOK_SECRET=''):
            self.assertNotContains(self.client.get(reverse('billing:plan')), 'Pagar un mes')
            self.pay()
        self.assertFalse(PlanPayment.objects.exists())

    def test_shows_current_and_next_plan(self):
        today = timezone.localdate()
        month = add_month(today)
        for plan, start in (('profesional', today), ('basico', month)):
            PlanPayment.objects.create(organization=self.org, plan=plan, amount=1, status='paid',
                                       period_start=start, period_end=add_month(start))
        response = self.client.get(reverse('billing:plan'))
        self.assertContains(response, 'Plan Profesional')
        self.assertContains(response, f'Desde el {month:%d/%m/%Y}: Básico')
        self.assertContains(response, f'El mes que pagues empieza el {add_month(month):%d/%m/%Y}')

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
