"""Las cuentas que ya existían no pierden nada de golpe.

Quien ya pagó en línea conserva su periodo; las demás reciben 30 días de prueba con todo.
"""
from datetime import timedelta

from django.db import migrations
from django.db.models import Max
from django.utils import timezone


def give_access(apps, schema_editor):
    Organization = apps.get_model('users', 'Organization')
    Subscription = apps.get_model('billing', 'Subscription')
    PlanPayment = apps.get_model('billing', 'PlanPayment')
    today = timezone.localdate()
    paid = dict(PlanPayment.objects.filter(status='paid', period_end__gte=today).exclude(plan='prueba')
                .values('organization').annotate(end=Max('period_end')).values_list('organization', 'end'))
    trial_ends = today + timedelta(days=29)
    Subscription.objects.bulk_create([
        Subscription(organization=organization, plan='sucursales', paid_until=paid.get(organization.pk),
                     trial_ends=None if organization.pk in paid else trial_ends)
        for organization in Organization.objects.filter(subscription__isnull=True)
    ])


class Migration(migrations.Migration):
    dependencies = [('billing', '0002_subscription')]
    operations = [migrations.RunPython(give_access, migrations.RunPython.noop)]
