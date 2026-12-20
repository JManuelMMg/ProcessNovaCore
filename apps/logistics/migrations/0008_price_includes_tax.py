from django.db import migrations, models


class Migration(migrations.Migration):
    """Las líneas existentes quedan en False (impuesto encima del precio); las nuevas, en True."""

    dependencies = [
        ('logistics', '0007_decimal_items'),
    ]

    operations = [
        migrations.AddField(
            model_name='orderitem',
            name='price_includes_tax',
            field=models.BooleanField(default=False),
        ),
        migrations.AlterField(
            model_name='orderitem',
            name='price_includes_tax',
            field=models.BooleanField(default=True),
        ),
    ]
