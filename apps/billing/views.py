from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from apps.users.models import Branch
from core.permissions import permission_required, tenant_required

from . import plans, services
from .models import STATUS_LABELS


@login_required
@tenant_required
@permission_required('users_manage')
def my_plan(request):
    organization = request.organization
    subscription = services.subscription_of(organization)
    context = {'subscription': subscription, 'plans': plans.PLANS.values()}
    if subscription:
        context.update(
            status=subscription.status(), status_label=STATUS_LABELS[subscription.status()],
            users=services.seats_used(organization), user_limit=subscription.user_limit(),
            branches=Branch.objects.filter(organization=organization, is_active=True).count(),
            branch_limit=subscription.branch_limit(),
            ai_limit=plans.AI_QUESTIONS_PER_MONTH if subscription.has_feature('ai') else 0,
        )
    return render(request, 'billing/plan.html', context)
