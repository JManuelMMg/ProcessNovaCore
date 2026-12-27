"""El ticket de venta: una sola página para cobrar y para reimprimir."""
import base64
import io
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from apps.users.testing import TenantTestCase

from .models import Sale, SaleItem, SalesPayment


class TicketTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        self.org.name, self.org.phone = 'Abarrotes Lupita', '722 111 2233'
        self.org.save()
        self.branch.address, self.branch.city = 'Av. Juárez 12', 'Toluca'
        self.branch.save()
        self.sale = self.make_sale(self.admin)

    def make_sale(self, user, status='paid'):
        sale = Sale.objects.create(organization=self.org, branch=self.branch, created_by=user,
                                   status=status, total=Decimal('200'), paid_amount=Decimal('500'),
                                   change_amount=Decimal('300'))
        SaleItem.objects.create(organization=self.org, sale=sale, product=self.product,
                                quantity=2, unit_price=Decimal('100'), unit_label='pza')
        SalesPayment.objects.create(organization=self.org, sale=sale, amount=Decimal('500'), method='cash')
        return sale

    def ticket(self, sale=None, query=''):
        return self.client.get(reverse('sales:ticket', args=[(sale or self.sale).pk]) + query)

    def test_carries_the_business_branch_cashier_and_payment(self):
        response = self.ticket()
        for text in ('Abarrotes Lupita', 'XAXX010101000', 'Matriz', 'Av. Juárez 12', 'Toluca', '722 111 2233',
                     self.sale.number, 'Le atendió: admin', 'Producto', '2 pza x $100.00', 'Efectivo',
                     '$200.00', '$500.00', '$300.00', 'Este ticket no es una factura'):
            self.assertContains(response, text)

    def test_offers_both_paper_widths_and_no_app_menu(self):
        response = self.ticket()
        self.assertContains(response, 'data-width="58"')
        self.assertContains(response, 'data-width="80"')
        self.assertContains(response, '@media print')
        self.assertNotContains(response, 'id="rail"')

    def test_prints_on_its_own_only_right_after_charging(self):
        self.assertContains(self.ticket(query='?print=1'), 'const autoPrint = true;')
        self.assertContains(self.ticket(), 'const autoPrint = false;')

    def test_a_cancelled_sale_says_so(self):
        self.assertContains(self.ticket(self.make_sale(self.admin, 'cancelled')), 'VENTA CANCELADA')

    def test_names_are_never_read_as_html(self):
        self.product.name = '<img src=x onerror=alert(1)>'
        self.product.save()
        response = self.ticket()
        self.assertContains(response, '&lt;img')
        self.assertNotContains(response, '<img src=x')

    def test_a_cashier_prints_their_own_sales_only(self):
        cashier = self.make_user('cajera', 'employee')
        mine = self.make_sale(cashier)
        self.client.force_login(cashier)
        self.assertEqual(self.ticket(mine).status_code, 200)
        self.assertEqual(self.ticket(self.sale).status_code, 404)

    def test_an_unpaid_sale_has_no_ticket(self):
        self.assertEqual(self.ticket(self.make_sale(self.admin, 'draft')).status_code, 404)

    def test_reprinting_from_the_history_opens_the_same_ticket(self):
        html = self.client.get(reverse('sales:sale_detail', args=[self.sale.pk])).content.decode()
        self.assertIn(reverse('sales:ticket', args=[self.sale.pk]), html)
        self.assertNotIn('window.print()', html)


class TicketDesignTests(TenantTestCase):
    """Cada negocio arma su ticket: logo, mensajes, qué datos salen y el ancho del papel."""

    URL = 'users:ticket_design'
    FIELDS = ('show_razon_social', 'show_rfc', 'show_address', 'show_phone',
              'show_cashier', 'show_customer', 'show_tax')

    def save(self, hide=(), **data):
        payload = {'header_message': '', 'footer_message': 'Gracias', 'paper': '80',
                   **{name: 'on' for name in self.FIELDS if name not in hide}, **data}
        return self.client.post(reverse(self.URL), payload)

    def ticket(self):
        sale = Sale.objects.create(organization=self.org, branch=self.branch, created_by=self.admin,
                                   status='paid', total=Decimal('100'))
        return self.client.get(reverse('sales:ticket', args=[sale.pk])).content.decode()

    def upload(self, width=900, height=300):
        buffer = io.BytesIO()
        Image.new('RGB', (width, height), 'black').save(buffer, 'PNG')
        return SimpleUploadedFile('logo.png', buffer.getvalue(), content_type='image/png')

    def test_messages_and_hidden_data_reach_the_ticket(self):
        self.assertRedirects(self.save(hide=('show_rfc', 'show_cashier'), header_message='Frutas <frescas>',
                                       footer_message='Vuelva pronto'), reverse(self.URL))
        html = self.ticket()
        self.assertIn('Frutas &lt;frescas&gt;', html)
        self.assertIn('Vuelva pronto', html)
        self.assertNotIn('XAXX010101000', html)
        self.assertNotIn('Le atendió', html)
        self.assertIn('Org SA', html)

    def test_the_logo_is_shrunk_kept_with_the_business_and_removable(self):
        self.save(logo=self.upload())
        self.org.refresh_from_db()
        data = self.org.ticket_settings['logo']
        image = Image.open(io.BytesIO(base64.b64decode(data.split(',', 1)[1])))
        self.assertLessEqual(image.width, 384)
        self.assertIn('src="data:image/png;base64,', self.ticket())
        self.save()  # guardar otra cosa no borra el logo
        self.assertIn('data:image/png', self.ticket())
        self.save(remove_logo='on')
        self.assertNotIn('data:image/png', self.ticket())

    def test_a_file_that_is_not_an_image_is_refused(self):
        response = self.save(logo=SimpleUploadedFile('logo.png', b'no soy imagen'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].errors['logo'])

    def test_the_chosen_paper_width_is_the_default(self):
        self.save(paper='58')
        self.assertIn('class="ticket w58"', self.ticket())

    def test_the_screen_has_a_preview_and_a_menu_entry(self):
        html = self.client.get(reverse(self.URL)).content.decode()
        self.assertIn('Vista previa', html)
        self.assertIn('class="ticket', html)
        self.assertIn('Diseño del ticket', html)

    def test_only_the_administrator_changes_the_design(self):
        self.client.force_login(self.make_user('cajera', 'employee'))
        self.assertNotEqual(self.client.get(reverse(self.URL)).status_code, 200)
        self.save(footer_message='Otro')
        self.org.refresh_from_db()
        self.assertEqual(self.org.ticket_settings, {})
