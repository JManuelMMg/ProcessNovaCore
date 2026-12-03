from django.db import migrations


def delete_draft_sales(apps, schema_editor):
    """Borra los carritos sin terminar: se capturaron con precios sin impuesto.

    Un borrador con pagos, reembolsos, ingresos o facturas se conserva; sus líneas
    mantienen la fórmula anterior.
    """
    Sale = apps.get_model('sales', 'Sale')
    drafts = Sale.objects.using(schema_editor.connection.alias).filter(status='draft')
    # Un filtro por relación: combinarlos en uno multiplicaría los JOIN.
    for relation in ('payments', 'refunds', 'incomes', 'invoices'):
        drafts = drafts.exclude(**{f'{relation}__isnull': False})
    # Las líneas se borran en cascada.
    drafts.delete()


class Migration(migrations.Migration):
    """Solo datos: en PostgreSQL debe ir en una transacción aparte de los cambios de esquema."""

    dependencies = [
        ('sales', '0010_price_includes_tax'),
        # Deben existir los vínculos de ingresos y facturas con la venta.
        ('finance', '0005_income_sale'),
    ]

    operations = [
        migrations.RunPython(delete_draft_sales, migrations.RunPython.noop),
    ]
