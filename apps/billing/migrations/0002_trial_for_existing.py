"""Las cuentas que ya existían reciben 30 días de prueba con todo, para no quitarles nada de golpe."""
from datetime import timedelta

from django.db import migrations
from django.utils import timezone


def give_trial(apps, schema_editor):
    Organization = apps.get_model('users', 'Organization')
    Subscription = apps.get_model('billing', 'Subscription')
    ends = timezone.localdate() + timedelta(days=29)
    Subscription.objects.bulk_create([
        Subscription(organization=organization, plan='sucursales', trial_ends=ends)
        for organization in Organization.objects.filter(subscription__isnull=True)
    ])


class Migration(migrations.Migration):
    dependencies = [('billing', '0001_initial')]
    operations = [migrations.RunPython(give_trial, migrations.RunPython.noop)]
