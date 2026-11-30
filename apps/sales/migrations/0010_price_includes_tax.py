from django.db import migrations, models


class Migration(migrations.Migration):
    """Las líneas existentes quedan en False (impuesto encima del precio); las nuevas, en True."""

    dependencies = [
        ('sales', '0009_copy_base_quantity'),
    ]

    operations = [
        migrations.AddField(
            model_name='saleitem',
            name='price_includes_tax',
            field=models.BooleanField(default=False),
        ),
        migrations.AlterField(
            model_name='saleitem',
            name='price_includes_tax',
            field=models.BooleanField(default=True),
        ),
    ]
