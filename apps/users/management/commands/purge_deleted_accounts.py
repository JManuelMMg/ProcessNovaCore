from django.core.management.base import BaseCommand

from apps.users.deletion import purge_due


class Command(BaseCommand):
    help = 'Borra los negocios dados de baja cuyo plazo de 7 días ya venció.'

    def handle(self, *args, **options):
        self.stdout.write(f'Negocios borrados: {purge_due()}')
