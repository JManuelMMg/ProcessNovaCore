from apps.notifications.models import Notification
from apps.users.testing import TenantTestCase

from .forms import LeadForm, OpportunityForm
from .models import Opportunity


class CrmTests(TenantTestCase):
    def test_lead_form_lists_organization_members(self):
        form = LeadForm(organization=self.org)
        self.assertEqual(list(form.fields['assigned_to'].queryset), [self.admin])

    def test_opportunity_form_lists_organization_members(self):
        form = OpportunityForm(organization=self.org)
        self.assertEqual(list(form.fields['assigned_to'].queryset), [self.admin])

    def test_opportunity_can_be_saved_and_won_notifies(self):
        opportunity = Opportunity.objects.create(organization=self.org, name='Trato', customer=self.customer)
        opportunity.stage = 'closed_won'
        opportunity.save()
        self.assertTrue(Notification.objects.filter(organization=self.org, type='opportunity').exists())
