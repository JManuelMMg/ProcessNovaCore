"""Los ingresos de ventas anteriores toman la sucursal de su venta."""
from django.db import migrations
from django.db.models import OuterRef, Subquery


def fill_income_branch(apps, schema_editor):
    Income = apps.get_model('finance', 'Income')
    Sale = apps.get_model('sales', 'Sale')
    Income.objects.filter(sale__isnull=False, branch__isnull=True).update(
        branch=Subquery(Sale.objects.filter(pk=OuterRef('sale_id')).values('branch_id')[:1]),
    )


class Migration(migrations.Migration):
    dependencies = [('finance', '0007_expense_branch_expense_cancel_reason_and_more')]

    operations = [migrations.RunPython(fill_income_branch, migrations.RunPython.noop)]
