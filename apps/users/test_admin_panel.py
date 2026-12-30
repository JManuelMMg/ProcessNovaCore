"""La consola de soporte (/admin/): mismo aspecto que el panel y solo para superusuarios."""
from decimal import Decimal

from django.contrib import admin
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from unfold.admin import ModelAdmin

from apps.sales.models import Sale
from core import admin_spanish

from .models import Branch, Organization, User
from .testing import TenantTestCase

LINK = 'Consola de soporte'


class AdminPanelTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        self.root = User.objects.create_superuser(username='root', email='root@example.test')

    def index(self, user):
        self.client.force_login(user)
        return self.client.get(reverse('admin:index'))

    def test_menu_is_grouped_in_plain_spanish(self):
        html = self.index(self.root).content.decode()
        for text in ('ProcessNova', 'Negocios y personas', 'Productos', 'Ventas y clientes', 'Dinero',
                     'Sucursales', reverse('admin:users_organization_changelist')):
            self.assertIn(text, html)

    def test_home_adds_up_the_sales_of_every_business(self):
        other = Organization.objects.create(name='Otro negocio', rfc='XBXX010101000',
                                            razon_social='Otro', regimen_fiscal='601', codigo_postal='01000')
        branch = Branch.objects.create(organization=other, name='Centro', is_main=True)
        Sale.objects.create(organization=self.org, branch=self.branch, total=Decimal('100'), status='paid')
        Sale.objects.create(organization=other, branch=branch, total=Decimal('50'), status='paid')
        Sale.objects.create(organization=other, branch=branch, total=Decimal('999'), status='cancelled')
        response = self.index(self.root)
        self.assertEqual(response.context['support']['sales_today'], Decimal('150'))
        self.assertEqual(response.context['support']['organizations'], 2)
        self.assertContains(response, '$150.00')
        self.assertContains(response, 'Otro negocio')
        self.assertContains(response, '<rect class="pn-bar" x=', count=14)

    def test_funnel_goal_and_pending_work_come_from_the_data(self):
        self.org.monthly_sales_goal = Decimal('200')
        self.org.save()
        Sale.objects.create(organization=self.org, branch=self.branch, total=Decimal('100'), status='paid')
        Organization.objects.create(name='Sin movimiento', rfc='XBXX010101000', razon_social='Otro',
                                    regimen_fiscal='601', codigo_postal='01000')
        support = self.index(self.root).context['support']
        self.assertEqual([step['n'] for step in support['funnel']][:1], [2])
        self.assertEqual(support['funnel'][2]['n'], 1)
        self.assertEqual(support['month']['targets'][0]['pct'], 50)
        self.assertEqual([(row['label'], row['n']) for row in support['todo']],
                         [('Negocios sin ventas en 7 días', 1)])
        self.assertEqual(support['plans']['total'], 2)

    def test_the_console_reads_in_spanish(self):
        admin_spanish.apply()
        self.client.force_login(self.root)
        html = self.client.get(reverse('admin:users_organization_changelist')).content.decode()
        for text in ('Buscar apartados', 'negocio'):
            self.assertIn(text, html)
        for text in ('Search apps and models', 'All applications'):
            self.assertNotIn(text, html)
        self.assertEqual(str(Organization._meta.get_field('name').verbose_name), 'nombre')

    def test_staff_who_are_not_superusers_see_no_figures(self):
        self.admin.is_staff = True
        self.admin.save()
        response = self.index(self.admin)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('support', response.context)

    def test_a_business_administrator_cannot_get_in(self):
        self.assertEqual(self.index(self.admin).status_code, 302)

    def test_only_superusers_get_the_link_in_the_app_menu(self):
        self.client.force_login(self.admin)
        self.assertNotContains(self.client.get(reverse('dashboard')), LINK)
        self.admin.is_superuser = self.admin.is_staff = True
        self.admin.save()
        self.assertContains(self.client.get(reverse('dashboard')), LINK)

    def test_every_screen_uses_the_theme_and_opens(self):
        self.client.force_login(self.root)
        for model, model_admin in admin.site._registry.items():
            name = f'admin:{model._meta.app_label}_{model._meta.model_name}'
            with self.subTest(model=name):
                self.assertIsInstance(model_admin, ModelAdmin)
                self.assertEqual(self.client.get(reverse(f'{name}_changelist')).status_code, 200)

    @override_settings(RATELIMIT_ENABLE=True)
    def test_too_many_password_attempts_are_blocked(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.client.logout()
        data = {'username': 'root', 'password': 'mala'}
        codes = [self.client.post(reverse('admin:login'), data).status_code for _ in range(11)]
        self.assertEqual(codes[:10], [200] * 10)
        self.assertEqual(codes[10], 429)
