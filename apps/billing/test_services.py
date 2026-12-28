from datetime import date
from decimal import Decimal
from unittest import mock

from django.utils import timezone

from apps.users.testing import TenantTestCase

from . import pey
from .models import PlanPayment, Subscription
from .services import confirm_payment

TODAY = date(2027, 1, 10)


class ConfirmPaymentTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(timezone, 'localdate', return_value=TODAY)
        patcher.start()
        self.addCleanup(patcher.stop)

    def payment(self, link='L1', **fields):
        return PlanPayment.objects.create(organization=self.org, plan='negocio', amount=Decimal('499.00'),
                                          link_id=link, **fields)

    def confirm(self, payment, status='PAID', amount=499.0):
        with mock.patch.object(pey, 'get_link', return_value={'status': status, 'amount': amount}):
            return confirm_payment(payment)

    def test_paid_link_adds_one_month(self):
        payment = self.payment()
        self.assertEqual(self.confirm(payment), 'paid')
        payment.refresh_from_db()
        self.assertEqual((payment.period_start, payment.period_end), (TODAY, date(2027, 2, 9)))
        self.assertIsNotNone(payment.paid_at)

    def test_second_payment_starts_where_first_ends(self):
        self.confirm(self.payment('L1'))
        second = self.payment('L2')
        self.confirm(second)
        second.refresh_from_db()
        self.assertEqual((second.period_start, second.period_end), (date(2027, 2, 10), date(2027, 3, 9)))

    def test_expired_period_starts_today(self):
        Subscription.objects.create(organization=self.org, plan='tiendita', paid_until=date(2026, 6, 1))
        payment = self.payment('L2')
        self.confirm(payment)
        payment.refresh_from_db()
        self.assertEqual(payment.period_start, TODAY)

    def test_repeated_confirmation_changes_nothing(self):
        payment = self.payment()
        self.confirm(payment)
        self.assertEqual(self.confirm(payment), 'paid')
        payment.refresh_from_db()
        self.assertEqual(payment.period_end, date(2027, 2, 9))

    def test_wrong_amount_goes_to_review(self):
        for index, amount in enumerate((1, None, 'x')):
            with self.subTest(amount=amount):
                payment = self.payment(f'W{index}')
                self.assertEqual(self.confirm(payment, amount=amount), 'review')
                payment.refresh_from_db()
                self.assertEqual((payment.status, payment.period_end), ('review', None))

    def test_not_paid_yet_stays_pending(self):
        payment = self.payment()
        for status in ('PENDING', 'PROCESSING', 'PARTIAL'):
            self.assertEqual(self.confirm(payment, status=status), 'pending')
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'pending')

    def test_integer_amount_matches(self):
        self.assertEqual(self.confirm(self.payment(), amount=499), 'paid')

    def subscription(self, **fields):
        return Subscription.objects.create(organization=self.org, **fields)

    def test_payment_activates_the_subscription(self):
        sub = self.subscription(plan='negocio', trial_ends=date(2027, 1, 15))
        self.confirm(self.payment())
        sub.refresh_from_db()
        self.assertEqual((sub.status(), sub.paid_until), ('active', date(2027, 2, 15)))
        self.assertIsNone(sub.founder_since)

    def test_yearly_payment_adds_twelve_months(self):
        self.confirm(self.payment(period='yearly'))
        self.assertEqual(Subscription.objects.get().paid_until, date(2028, 1, 9))

    def test_paying_the_founder_price_takes_a_spot(self):
        payment = self.payment()
        PlanPayment.objects.filter(pk=payment.pk).update(amount=Decimal('399'))
        payment.refresh_from_db()
        self.assertEqual(self.confirm(payment, amount=399), 'paid')
        self.assertEqual(Subscription.objects.get().founder_since, TODAY)

    def test_another_plan_while_one_is_paid_goes_to_review(self):
        sub = self.subscription(plan='sucursales', paid_until=date(2027, 3, 1))
        self.assertEqual(self.confirm(self.payment()), 'review')
        sub.refresh_from_db()
        self.assertEqual((sub.plan, sub.paid_until), ('sucursales', date(2027, 3, 1)))

    def test_old_plan_payment_gives_full_access(self):
        payment = self.payment()
        PlanPayment.objects.filter(pk=payment.pk).update(plan='basico', amount=Decimal('949'))
        payment.refresh_from_db()
        self.assertEqual(self.confirm(payment, amount=949), 'paid')
        sub = Subscription.objects.get()
        self.assertEqual((sub.plan, sub.founder_since), ('sucursales', None))
        self.assertEqual(payment.plan_label, 'Básico')
