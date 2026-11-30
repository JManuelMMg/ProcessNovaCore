from django.db import migrations
from django.db.models import F


def copy_quantity_to_base(apps, schema_editor):
    """Las líneas existentes se vendieron en unidad base (factor 1)."""
    SaleItem = apps.get_model('sales', 'SaleItem')
    SaleItem.objects.using(schema_editor.connection.alias).update(base_quantity=F('quantity'))


class Migration(migrations.Migration):
    """Solo datos: en PostgreSQL debe ir en una transacción aparte de los cambios de esquema."""

    dependencies = [
        ('sales', '0008_unit_lines'),
    ]

    operations = [
        migrations.RunPython(copy_quantity_to_base, migrations.RunPython.noop),
    ]
