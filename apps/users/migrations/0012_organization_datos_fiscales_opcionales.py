from django.db import migrations, models


class Migration(migrations.Migration):
    """Quien entra con Google registra su negocio sin datos fiscales."""

    dependencies = [('users', '0011_organization_ticket_settings')]

    operations = [
        migrations.AlterField(
            model_name='organization', name='rfc',
            field=models.CharField(blank=True, max_length=13, null=True, unique=True),
        ),
        migrations.AlterField(
            model_name='organization', name='razon_social',
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AlterField(
            model_name='organization', name='regimen_fiscal',
            field=models.CharField(blank=True, max_length=100),
        ),
    ]
