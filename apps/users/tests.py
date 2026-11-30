from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.urls import reverse

from core.permissions import has_permission

from .forms import UserInviteForm
from .models import Membership, UserInvitation
from .testing import TenantTestCase


class DeactivatedMemberTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        self.employee = self.make_user('emp', 'employee')
        self.employee_client = self.client_class()
        self.employee_client.force_login(self.employee)

    def test_loses_access_immediately(self):
        self.assertEqual(self.employee_client.get(reverse('sales:pos')).status_code, 200)
        self.client.post(reverse('users:user_deactivate', args=[self.employee.pk]))
        self.assertEqual(self.employee_client.get(reverse('sales:pos')).status_code, 302)

    def test_inactive_admin_has_no_permissions(self):
        Membership.objects.filter(user=self.employee).update(role='admin_central', is_active=False)
        self.employee.refresh_from_db()
        self.assertFalse(has_permission(self.employee, 'users_manage'))

    def test_deactivate_requires_post(self):
        response = self.client.get(reverse('users:user_deactivate', args=[self.employee.pk]))
        self.assertEqual(response.status_code, 405)
        self.assertTrue(Membership.objects.get(user=self.employee).is_active)

    def test_revoke_invitation_requires_post(self):
        invitation = UserInvitation.objects.create(organization=self.org, email='x@example.test')
        response = self.client.get(reverse('users:invitation_revoke', args=[invitation.pk]))
        self.assertEqual(response.status_code, 405)
        self.assertTrue(UserInvitation.objects.filter(pk=invitation.pk).exists())


class PasswordPolicyTests(TenantTestCase):
    def test_nine_characters_is_too_short(self):
        with self.assertRaises(ValidationError):
            validate_password('Zq7!mvR2x')

    def test_team_member_form_validates_password(self):
        form = UserInviteForm(data={
            'username': 'nuevo', 'email': 'n@example.test', 'role': 'employee',
            'branch': self.branch.pk, 'password1': '123', 'password2': '123',
        }, organization=self.org)
        self.assertFalse(form.is_valid())
        self.assertIn('password1', form.errors)


class RedirectSafetyTests(TenantTestCase):
    def test_branch_switch_ignores_external_referer(self):
        response = self.client.post(
            reverse('users:branch_switch'), {'branch_id': self.branch.pk},
            HTTP_REFERER='https://example.org/phish',
        )
        self.assertEqual(response['Location'], reverse('dashboard'))
