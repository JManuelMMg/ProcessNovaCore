from decimal import Decimal

from django.db import connection, migrations
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.loader import MigrationLoader
from django.test import SimpleTestCase, TransactionTestCase

# Última migración de cada app antes de la etapa de unidades.
BEFORE_UNITS = [
    ('inventory', '0008_remove_product_product_org_name_idx_and_more'),
    ('sales', '0007_remove_sale_sale_org_status_date_idx_and_more'),
    ('logistics', '0006_auto_20260620_2344'),
]
# No tienen reversa: en producción no se puede volver atrás de forma automática.
IRREVERSIBLE = [('inventory', '0010_tax_inclusive_prices')]


class MigrationTestCase(TransactionTestCase):
    def setUp(self):
        # La base queda al día para las pruebas siguientes, aunque esta falle.
        self.addCleanup(self.restore)

    def restore(self):
        # `rewind` marca como no aplicada una migración sin reversa que ya no es la última de su
        # app. Si la última sigue aplicada, `migrate` hasta las hojas no vería ese hueco.
        applied = MigrationExecutor(connection).loader.applied_migrations
        missing = [node for node in IRREVERSIBLE if node not in applied]
        if missing:
            self.migrate(missing)
        self.migrate()

    def migrate(self, targets=None):
        """Migra a `targets` (por defecto, al final) y devuelve los modelos de ese punto."""
        executor = MigrationExecutor(connection)
        executor.migrate(targets or executor.loader.graph.leaf_nodes())
        # `loader.project_state(nodos)` depende del orden de los nodos y falla a veces, porque
        # users.0006_add_indexes no declara que necesita Branch. Esto usa el orden de `migrate`.
        executor = MigrationExecutor(connection)
        return executor._create_project_state(with_applied_migrations=True).apps

    def rewind(self, targets):
        """Regresa la base de prueba a `targets`, olvidando antes las migraciones sin reversa."""
        recorder = MigrationExecutor(connection).recorder
        for app, name in IRREVERSIBLE:
            recorder.record_unapplied(app, name)
        return self.migrate(targets)


class MigrationStructureTests(SimpleTestCase):
    def test_data_and_schema_changes_are_not_mixed(self):
        """PostgreSQL aborta si una transacción cambia datos y luego altera la tabla o crea índices."""
        first = {app: int(name[:4]) + 1 for app, name in BEFORE_UNITS}
        checked = 0
        for (app, name), migration in MigrationLoader(None).disk_migrations.items():
            if app not in first or int(name[:4]) < first[app]:
                continue
            checked += 1
            is_data = [
                isinstance(op, (migrations.RunPython, migrations.RunSQL))
                for op in migration.operations
            ]
            with self.subTest(migration=f'{app}.{name}'):
                self.assertTrue(all(is_data) or not any(is_data))
        self.assertGreaterEqual(checked, len(BEFORE_UNITS))

    def test_price_conversion_runs_after_flags_and_draft_cleanup(self):
        """Si `migrate` se detiene a la mitad, los precios no cambian sin sus banderas."""
        plan = MigrationLoader(None).graph.forwards_plan(IRREVERSIBLE[0])
        for node in (
            ('sales', '0010_price_includes_tax'),
            ('sales', '0011_delete_draft_sales'),
            ('logistics', '0008_price_includes_tax'),
        ):
            self.assertIn(node, plan)

    def test_no_add_field_of_a_column_that_already_exists(self):
        """PostgreSQL rechaza la columna repetida; SQLite reconstruye la tabla y lo oculta."""
        loader = MigrationLoader(None)
        plan = []
        for leaf in loader.graph.leaf_nodes():
            plan += [node for node in loader.graph.forwards_plan(leaf) if node not in plan]

        state = loader.project_state(nodes=[], at_end=False)
        duplicated = []
        for app, name in plan:
            for op in loader.graph.nodes[app, name].operations:
                if isinstance(op, migrations.AddField):
                    if op.name in state.models[app, op.model_name_lower].fields:
                        duplicated.append(f'{app}.{name}: {op.model_name}.{op.name}')
                op.state_forwards(app, state)
        self.assertEqual(duplicated, [])


class BaseQuantityMigrationTests(MigrationTestCase):
    def test_existing_sale_lines_get_base_quantity(self):
        old = self.rewind(BEFORE_UNITS).get_model
        org = old('users', 'Organization').objects.create(name='Org', rfc='XAXX010101000')
        product = old('inventory', 'Product').objects.create(
            organization=org, name='Producto', sku='S1', price=Decimal('100'),
        )
        sale = old('sales', 'Sale').objects.create(organization=org, number='V1', status='paid')
        quantities = {}
        for quantity, returned in ((3, 1), (25, 0)):
            line = old('sales', 'SaleItem').objects.create(
                organization=org, sale=sale, product=product, quantity=quantity,
                returned_quantity=returned, unit_price=Decimal('100'),
            )
            quantities[line.pk] = (quantity, returned)

        SaleItem = self.migrate().get_model('sales', 'SaleItem')

        self.assertEqual(SaleItem.objects.count(), len(quantities))
        for line in SaleItem.objects.all():
            quantity, returned = quantities[line.pk]
            self.assertEqual(line.base_quantity, quantity)
            self.assertEqual(line.quantity, quantity)
            self.assertEqual(line.returned_quantity, returned)
            self.assertEqual(line.unit_factor, 1)
