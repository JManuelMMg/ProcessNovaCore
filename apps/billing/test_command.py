from decimal import Decimal
from io import StringIO
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import override_settings

from apps.users.testing import TenantTestCase

from . import pey
from .models import PlanPayment


@override_settings(PEY_API_KEY='k', PEY_WEBHOOK_SECRET='whsec_x', PUBLIC_BASE_URL='https://x.test')
class TestChargeCommandTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(pey, 'create_link', return_value=('L1', 'https://pay.pey.mx/L1'))
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_command(self, org=None, monto='0.01'):
        out = StringIO()
        call_command('cobro_de_prueba', str(org or self.org.pk), '--monto', monto, stdout=out)
        return out.getvalue()

    def test_prints_link(self):
        self.assertIn('https://pay.pey.mx/L1', self.run_command())
        payment = PlanPayment.objects.get()
        self.assertEqual((payment.plan, payment.amount, payment.plan_label),
                         ('prueba', Decimal('0.01'), 'Cobro de prueba'))

    def test_rejects_unknown_business_amount_and_missing_key(self):
        for kwargs in ({'org': 999999}, {'monto': '0'}, {'monto': '21'}, {'monto': '0.001'},
                       {'monto': 'abc'}, {'monto': 'NaN'}):
            with self.subTest(**kwargs), self.assertRaises(CommandError):
                self.run_command(**kwargs)
        for setting in ('PEY_API_KEY', 'PUBLIC_BASE_URL'):
            with override_settings(**{setting: ''}), self.assertRaises(CommandError):
                self.run_command()
        self.assertFalse(PlanPayment.objects.exists())
