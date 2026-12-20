from decimal import ROUND_HALF_UP, Decimal

from django.db import migrations

BATCH = 500


def add_tax_to_prices(apps, schema_editor):
    """El precio de cada producto gravado pasa a incluir su impuesto.

    PriceChange guarda el precio anterior; un producto que ya lo tiene no se vuelve a convertir.
    """
    db = schema_editor.connection.alias
    Product = apps.get_model('inventory', 'Product')
    PriceChange = apps.get_model('inventory', 'PriceChange')
    # Subconsulta en vez de JOIN: PostgreSQL no bloquea filas del lado opcional de un LEFT JOIN.
    pending = Product.objects.using(db).select_for_update().filter(
        is_taxable=True, tax_rate__gt=0,
    ).exclude(
        pk__in=PriceChange.objects.using(db).values('product_id'),
    ).order_by('pk')

    products, changes = [], []
    for product in pending:
        new_price = (product.price * (100 + product.tax_rate) / 100).quantize(
            Decimal('0.01'), rounding=ROUND_HALF_UP,
        )
        if new_price == product.price:
            continue
        changes.append(PriceChange(
            organization_id=product.organization_id, product_id=product.pk,
            old_price=product.price, new_price=new_price, tax_rate=product.tax_rate,
        ))
        product.price = new_price
        products.append(product)

    PriceChange.objects.using(db).bulk_create(changes, batch_size=BATCH)
    Product.objects.using(db).bulk_update(products, ['price'], batch_size=BATCH)


class Migration(migrations.Migration):
    """Solo datos y sin reversa automática: los precios anteriores quedan en PriceChange.

    Va al final: las líneas ya tienen su bandera y los borradores ya se borraron.
    """

    dependencies = [
        ('inventory', '0009_units_presentations'),
        ('sales', '0011_delete_draft_sales'),
        ('logistics', '0008_price_includes_tax'),
    ]

    operations = [
        migrations.RunPython(add_tax_to_prices),
    ]
