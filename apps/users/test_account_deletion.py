"""Eliminar cuenta: quién se borra, cuándo y qué se guarda para el panel de soporte."""
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.core.cache import cache
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.billing.models import PlanPayment
from apps.inventory.models import ProductPresentation
from apps.sales.models import Sale

from . import deletion
from .models import AccountDeletion, Membership, Organization, User
from .testing import TenantTestCase

SURVEY = {'rating': '2', 'reason': 'price', 'comment': 'Muy caro'}


class Base(TenantTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.admin.set_password('clave-segura-123')
        self.admin.save()
        self.client.force_login(self.admin)

    def delete_business(self, **extra):
        data = {'password': 'clave-segura-123', 'business_name': 'Org', **SURVEY, **extra}
        return self.client.post(reverse('delete_account'), data)


class EmployeeTests(Base):
    def test_leaves_at_once_and_the_sales_stay_without_the_name(self):
        cashier = self.make_user('cajero', 'employee')
        cashier.set_password('clave-segura-123')
        cashier.save()
        sale = self.paid_sale()
        Sale.objects.filter(pk=sale.pk).update(created_by=cashier)
        self.client.force_login(cashier)

        response = self.client.post(reverse('delete_account'), {'password': 'clave-segura-123', **SURVEY})

        self.assertRedirects(response, reverse('account_deleted'))
        self.assertFalse(User.objects.filter(username='cajero').exists())
        sale.refresh_from_db()
        self.assertIsNone(sale.created_by)
        record = AccountDeletion.objects.get()
        self.assertEqual((record.kind, record.status, record.rating, record.reason, record.comment),
                         ('account', 'done', 2, 'price', 'Muy caro'))
        self.assertEqual(record.contact_email, '')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_a_wrong_password_deletes_nothing(self):
        response = self.client.post(reverse('delete_account'), {'password': 'otra', 'business_name': 'Org'})

        self.assertEqual(response.status_code, 200)
        self.assertFalse(AccountDeletion.objects.exists())
        self.assertTrue(User.objects.get(pk=self.admin.pk).is_active)

    def test_an_admin_with_another_admin_only_removes_himself(self):
        self.make_user('socio', 'admin_central')

        self.client.post(reverse('delete_account'), {'password': 'clave-segura-123'})

        self.assertFalse(User.objects.filter(pk=self.admin.pk).exists())
        self.assertTrue(Organization.objects.filter(pk=self.org.pk).exists())
        self.assertIsNone(AccountDeletion.objects.get().rating)

    def test_support_accounts_cannot_delete_themselves(self):
        User.objects.filter(pk=self.admin.pk).update(is_staff=True)

        response = self.client.post(reverse('delete_account'), {'password': 'clave-segura-123'})

        self.assertEqual(response.status_code, 403)
        self.assertFalse(AccountDeletion.objects.exists())


class BusinessTests(Base):
    def test_the_owner_must_write_the_business_name(self):
        response = self.delete_business(business_name='otro')

        self.assertEqual(response.status_code, 200)
        self.assertFalse(AccountDeletion.objects.exists())

    def test_is_blocked_at_once_and_kept_seven_days(self):
        cashier = self.make_user('cajero', 'employee')

        self.delete_business()

        record = AccountDeletion.objects.get()
        self.assertEqual((record.kind, record.status, record.rating), ('business', 'pending', 2))
        self.assertAlmostEqual(record.purge_at, timezone.now() + timedelta(days=7), delta=timedelta(minutes=1))
        self.assertTrue(Organization.objects.filter(pk=self.org.pk).exists())
        self.assertFalse(User.objects.get(pk=self.admin.pk).is_active)
        self.assertFalse(User.objects.get(pk=cashier.pk).is_active)
        self.assertEqual(deletion.purge_due(), 0)

    def test_support_can_restore_it_before_the_date(self):
        inactive = self.make_user('baja', 'employee')
        User.objects.filter(pk=inactive.pk).update(is_active=False)
        self.delete_business()

        self.assertTrue(deletion.restore(AccountDeletion.objects.get()))

        self.assertTrue(User.objects.get(pk=self.admin.pk).is_active)
        self.assertFalse(User.objects.get(pk=inactive.pk).is_active)  # ya estaba desactivado
        self.assertEqual(AccountDeletion.objects.get().status, 'cancelled')

    def test_after_seven_days_everything_goes_and_payments_are_kept(self):
        presentation = ProductPresentation.objects.create(
            organization=self.org, product=self.product, name='Caja', factor=Decimal('12'), price=Decimal('1000'))
        sale = self.paid_sale()
        sale.items.update(presentation=presentation)  # PROTECT: no debe trabar el borrado
        PlanPayment.objects.create(organization=self.org, plan='negocio', amount=Decimal('499'),
                                   status='paid', link_id='abc', paid_at=timezone.now())
        self.delete_business()
        AccountDeletion.objects.update(purge_at=timezone.now() - timedelta(minutes=1))

        call_command('purge_deleted_accounts', stdout=StringIO())

        self.assertFalse(Organization.objects.filter(pk=self.org.pk).exists())
        self.assertFalse(User.objects.filter(pk=self.admin.pk).exists())
        record = AccountDeletion.objects.get()
        self.assertEqual((record.status, record.contact_email, record.organization_name), ('done', '', 'Org'))
        self.assertEqual([(p['amount'], p['link_id']) for p in record.payments], [('499.00', 'abc')])

    def test_the_purge_also_runs_with_a_visit(self):
        self.delete_business()
        AccountDeletion.objects.update(purge_at=timezone.now() - timedelta(minutes=1))
        cache.clear()

        self.client.get(reverse('login'))

        self.assertFalse(Organization.objects.filter(pk=self.org.pk).exists())

    def test_a_read_only_account_can_still_leave(self):
        with patch('apps.billing.models.Subscription.status', return_value='readonly'):
            self.delete_business()

        self.assertEqual(AccountDeletion.objects.count(), 1)


class GoogleAccountTests(Base):
    def setUp(self):
        super().setUp()
        self.admin.set_unusable_password()
        self.admin.save()
        self.client.force_login(self.admin)

    def test_confirms_with_a_link_sent_by_email(self):
        with patch.object(deletion, 'send_email') as send:
            self.client.post(reverse('delete_account'), {'business_name': 'Org', **SURVEY})

        self.assertFalse(AccountDeletion.objects.exists())
        to, _, body = send.call_args.args[:3]
        self.assertEqual(to, self.admin.email)
        url = next(word for word in body.split() if word.startswith('http'))
        path = url.split('testserver')[1]

        self.assertEqual(self.client.get(path).status_code, 200)  # abrir el enlace aún no borra
        self.assertFalse(AccountDeletion.objects.exists())
        self.client.post(path)
        record = AccountDeletion.objects.get()
        self.assertEqual((record.kind, record.rating), ('business', 2))

    def test_without_email_it_says_who_to_write_to(self):
        with patch.object(deletion, 'send_email', side_effect=ValueError('sin correo')):
            response = self.client.post(reverse('delete_account'), {'business_name': 'Org'})

        self.assertContains(response, 'contactoisfaj@gmail.com')
        self.assertFalse(AccountDeletion.objects.exists())


class PagesTests(Base):
    def test_the_form_asks_for_a_rating_and_warns_the_owner(self):
        html = self.client.get(reverse('delete_account')).content.decode()

        self.assertEqual(html.count('name="rating"'), 5)
        self.assertIn('7 días', html)
        self.assertIn('name="business_name"', html)

    def test_profile_and_public_page_lead_to_it(self):
        self.assertContains(self.client.get(reverse('user_profile')), reverse('delete_account'))
        self.client.logout()
        self.assertContains(self.client.get(reverse('account_deletion_info')), 'contactoisfaj@gmail.com')

    def test_the_support_panel_shows_the_analytics(self):
        self.delete_business()
        boss = User.objects.create_superuser(username='jefe', email='jefe@example.test', password='x-123456789')
        self.client.force_login(boss)

        home = self.client.get(reverse('admin:index'))
        listing = self.client.get(reverse('admin:users_accountdeletion_changelist'))

        self.assertContains(home, 'Cuentas eliminadas')
        self.assertContains(home, 'Muy caro')
        self.assertEqual(home.context['support']['leaving']['average'], 2)
        self.assertEqual(listing.status_code, 200)
