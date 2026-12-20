from apps.users.testing import TenantTestCase
from core.permissions import has_permission

from .models import Interaction


class DataAndPermissionsTests(TenantTestCase):
    def test_paid_sale_no_longer_creates_a_note(self):
        sale = self.paid_sale()
        sale.customer = self.customer
        sale.status = 'draft'
        sale.save()
        sale.status = 'paid'
        sale.save()
        self.assertEqual(Interaction.objects.count(), 0)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.total_orders, 1)

    def test_permissions(self):
        manager = self.make_user('manager', 'branch_manager')
        employee = self.make_user('employee', 'employee')
        for module in ('crm_amounts', 'crm_delete'):
            self.assertTrue(has_permission(self.admin, module))
            self.assertTrue(has_permission(manager, module))
            self.assertFalse(has_permission(employee, module))
        for user in (self.admin, manager, employee):
            self.assertTrue(has_permission(user, 'crm'))

    def test_new_note_types_exist(self):
        types = dict(Interaction.INTERACTION_TYPE_CHOICES)
        self.assertEqual((types['visit'], types['whatsapp'], types['note']),
                         ('Visita', 'WhatsApp', 'Nota'))
