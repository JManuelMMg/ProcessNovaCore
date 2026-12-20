from apps.sales.test_migrations import MigrationTestCase

# Estado anterior a los giros.
BEFORE = [
    ('users', '0009_remove_branch_branch_org_active_idx_and_more'),
    ('inventory', '0010_tax_inclusive_prices'),
]


class BusinessTypesMigrationTests(MigrationTestCase):
    def test_existing_rows_get_their_defaults(self):
        # `migrate` y no `rewind`: solo hay que deshacer dos AddField, y `rewind` además marca
        # como no aplicadas las migraciones sin reversa, con lo que el plan mezcla direcciones.
        old = self.migrate(BEFORE).get_model
        org = old('users', 'Organization').objects.create(name='Org', rfc='XAXX010101000')
        old('inventory', 'Category').objects.create(organization=org, name='Vieja')

        new = self.migrate().get_model

        organization = new('users', 'Organization').objects.get(pk=org.pk)
        self.assertEqual(organization.business_types, ['general'])
        self.assertEqual(new('inventory', 'Category').objects.get(name='Vieja').default_unit, '')
