import csv

from django.core.management.base import BaseCommand

from apps.inventory.models import PriceChange


def _cell(text):
    """Evita que un nombre capturado por un usuario se ejecute como fórmula en la hoja."""
    text = text or ''
    return f"'{text}" if text.startswith(('=', '+', '-', '@')) else text


class Command(BaseCommand):
    help = 'Imprime en CSV los precios que cambiaron al incluir el impuesto.'

    def handle(self, *args, **options):
        writer = csv.writer(self.stdout, lineterminator='\n')
        writer.writerow(
            ['organizacion', 'sku', 'producto', 'precio_anterior', 'precio_nuevo', 'tasa'],
        )
        changes = PriceChange.objects.select_related('organization', 'product').order_by(
            'organization__name', 'organization_id', 'product__sku', 'product_id',
        )
        for change in changes.iterator():
            writer.writerow([
                _cell(change.organization.name), _cell(change.product.sku),
                _cell(change.product.name),
                change.old_price, change.new_price, change.tax_rate,
            ])
