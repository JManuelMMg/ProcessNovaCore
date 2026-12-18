"""Pantallas de inventario: lo que se ve, con qué palabras y quién lo ve."""
import re
from decimal import Decimal as D

from django.conf import settings
from django.urls import reverse

from apps.sales.test_pos_page import PageParser, async_script, needs_node, node
from apps.users.models import Branch

from .models import Category, Stock, StockMovement
from .services import add_stock
from .test_stock_entry import StockEntryTestCase

PAGE_JS = settings.BASE_DIR / 'tests' / 'js' / 'inline_page.js'
LISTS = ('product_list', 'stock_list', 'movement_list', 'category_list')


class PageCase(StockEntryTestCase):
    def html(self, name, *args):
        response = self.client.get(reverse(f'inventory:{name}', args=args))
        self.assertEqual(response.status_code, 200)
        return re.sub(r'\s+', ' ', response.content.decode())

    def main(self, name, *args):
        """Solo el contenido: el riel también tiene enlaces con aria-current."""
        html = self.html(name, *args)
        return html[html.index('<main'):html.index('</main>')]


class LabelTests(PageCase):
    def test_product_form_errors_name_the_field_in_spanish(self):
        response = self.client.post(reverse('inventory:product_create'), {
            'name': 'Otro', 'sku': 'X-1', 'barcode': 'CEM-1', 'base_unit': 'pza', 'price': '1',
            'tax_rate': '16', 'presentations-TOTAL_FORMS': '0', 'presentations-INITIAL_FORMS': '0',
        })
        html = response.content.decode()
        self.assertIn('Código de barras: Este código', html)
        self.assertNotIn('Barcode', html)

    def test_category_form_labels_are_in_spanish(self):
        html = self.main('category_create')
        for label in ('Nombre', 'Descripción', 'Categoría padre'):
            self.assertRegex(html, rf'<label[^>]*>\s*{label}')
        for english in ('>Name', '>Description', '>Parent'):
            self.assertNotIn(english, html)


class ListTests(PageCase):
    def setUp(self):
        super().setUp()
        add_stock(self.cement, self.branch, '0.5', user=self.admin)

    def test_each_list_marks_its_tab(self):
        for name in LISTS:
            url = reverse(f'inventory:{name}')
            current = re.findall(r'<a href="([^"]+)"[^>]*aria-current="page"', self.main(name))
            self.assertEqual(current, [url], name)

    def test_low_stock_row_says_so_in_words(self):
        Stock.objects.filter(product=self.cement).update(min_quantity=D('1'))
        rows = re.findall(r'<tr[^>]*>.*?</tr>', self.main('stock_list'))
        cement = next(row for row in rows if 'Cemento' in row)
        self.assertIn('Bajo', cement)
        product = next(row for row in rows if 'Producto' in row and '<td' in row)
        self.assertNotIn('Bajo', product)

    def test_inactive_product_is_marked(self):
        self.soda.is_active = False
        self.soda.save()
        rows = re.findall(r'<tr[^>]*>.*?</tr>', self.main('product_list'))
        soda = next(row for row in rows if 'Refresco' in row)
        cement = next(row for row in rows if 'Cemento' in row)
        self.assertIn('Inactivo', soda)
        self.assertNotIn('Inactivo', cement)

    def test_cells_carry_their_heading_for_narrow_screens(self):
        for name in ('product_list', 'stock_list', 'movement_list'):
            html = self.main(name)
            self.assertIn('class="tabla"', html, name)
            self.assertRegex(html, r'<td[^>]*data-th="', name)


class DetailTests(PageCase):
    def setUp(self):
        super().setUp()
        add_stock(self.cement, self.branch, '2', user=self.admin)

    def test_detail_never_shows_none_and_names_the_branch(self):
        html = self.main('product_detail', self.cement.pk)
        self.assertNotIn('None', html)
        rows = re.findall(r'<tr[^>]*>.*?</tr>', html)
        movement = next(row for row in rows if 'Entrada' in row)
        self.assertIn('Matriz', movement)

    def test_detail_movements_of_other_branches_are_hidden_from_branch_staff(self):
        north = Branch.objects.create(organization=self.org, name='Sucursal Norte')
        add_stock(self.cement, north, '7', user=self.admin)
        self.assertIn('Sucursal Norte', self.main('product_detail', self.cement.pk))
        self.client.force_login(self.make_user('cajero', 'employee'))
        html = self.main('product_detail', self.cement.pk)
        self.assertNotIn('Sucursal Norte', html)
        self.assertNotIn('7 kg', html)
        self.assertEqual(StockMovement.objects.filter(product=self.cement).count(), 2)

    def test_detail_lists_presentations_with_their_price(self):
        self.make_presentation(
            self.cement, name='Saco 25 kg', factor=D('25'), price=D('180'), is_active=False,
        )
        rows = re.findall(r'<tr[^>]*>.*?</tr>', self.main('product_detail', self.cement.pk))
        sack = next(row for row in rows if 'Bulto 50 kg' in row)
        for text in ('50 kg', 'BULTO-50', '$400.00', 'Calculado'):
            self.assertIn(text, sack)
        small = next(row for row in rows if 'Saco 25 kg' in row)
        for text in ('$180.00', 'Precio propio', 'Inactiva'):
            self.assertIn(text, small)

    def test_category_list_is_reachable_from_the_tabs(self):
        Category.objects.create(organization=self.org, name='Agregados')
        self.assertIn(reverse('inventory:category_list'), self.main('product_list'))
        self.assertIn('Agregados', self.main('category_list'))


@needs_node
class ScriptTests(PageCase):
    def run_page(self, name, body):
        """Abre la pantalla en node y ejecuta `body`, que tiene `page` y `settle`."""
        html = self.client.get(reverse(f'inventory:{name}')).content.decode()
        main = html[html.index('<main'):html.index('</main>')]
        parser = PageParser(main)
        data = re.search(r'<script id="products-data"[^>]*>(.*?)</script>', main, re.S)
        for element in parser.elements:
            if element['id'] == 'products-data':
                element['text'] = data.group(1)
        scripts = [
            text for src, text in parser.scripts if not src and not text.lstrip().startswith('[')
        ]
        return node(
            async_script('const page = harness.createPage(input);', body),
            {'elements': parser.elements, 'scripts': scripts}, PAGE_JS,
        )

    def test_category_window_shows_a_server_failure(self):
        out = self.run_page('product_create', '''
            page.el('modal-cat-name').value = 'Granos';
            const saving = page.run('saveCategoryModal()');
            const button = page.el('modal-cat-save');
            const during = [button.disabled, button.textContent];
            await page.offline();
            await saving;
            const error = page.el('modal-cat-error');
            return {during, after: button.disabled, text: error.textContent,
                    shown: !error.classList.contains('hidden'), alerts: page.alerts};
        ''')
        self.assertEqual(out['during'], [True, 'Procesando…'])
        self.assertEqual((out['after'], out['shown'], out['alerts']), (False, True, []))
        self.assertIn('No se pudo crear la categoría', out['text'])

    def test_intake_button_waits_for_the_server(self):
        out = self.run_page('stock_intake', '''
            const code = page.el('barcode-input');
            const button = page.el('confirm-stock');
            code.value = 'CEM-1';
            page.el('quantity-input').value = '3';
            page.run("confirmAndAddStock('scan')");
            const sending = page.run('processConfirmedStock()');
            const during = [button.disabled, button.textContent];
            // El siguiente escaneo llega antes de la respuesta: ni se envía ni se pierde.
            code.value = 'SODA-1';
            page.run("confirmAndAddStock('scan')");
            const early = page.el('result').textContent;
            await page.reply({success: true, product_name: 'Cemento', new_quantity: 3, unit: 'kg'});
            await sending;
            return {during, early, sent: page.requests.length, after: button.disabled,
                    label: button.textContent, kept: code.value,
                    quantity: page.el('quantity-input').value,
                    result: page.el('result').textContent};
        ''')
        self.assertEqual(out['during'], [True, 'Procesando…'])
        self.assertIn('Espera', out['early'])
        self.assertEqual((out['sent'], out['after'], out['kept']), (1, False, 'SODA-1'))
        self.assertEqual(out['label'], 'Confirmar y reabastecer')
        # La cantidad de la entrada anterior no se queda para la siguiente.
        self.assertEqual(out['quantity'], '1')
        self.assertIn('Cemento', out['result'])

    def test_intake_error_stays_and_is_in_spanish(self):
        out = self.run_page('stock_intake', '''
            const enter = async (answer) => {
                page.el('barcode-input').value = 'CEM-1';
                page.el('quantity-input').value = '1';
                page.run("confirmAndAddStock('scan')");
                const sending = page.run('processConfirmedStock()');
                await answer();
                await sending;
            };
            const result = page.el('result');
            // El aviso de éxito tiene un reloj para irse: no debe llevarse el error siguiente.
            await enter(() => page.reply(
                {success: true, product_name: 'Cemento', new_quantity: 1, unit: 'kg'}));
            await enter(() => page.replyHtml(500));
            page.runTimers();
            return {text: result.textContent, shown: !result.classList.contains('hidden'),
                    code: page.el('barcode-input').value};
        ''')
        self.assertEqual(
            out['text'],
            'No se pudo guardar la entrada. Revisa la conexión e intenta de nuevo.',
        )
        self.assertEqual((out['shown'], out['code']), (True, 'CEM-1'))

    def test_intake_marks_the_selected_mode_and_escape_closes(self):
        out = self.run_page('stock_intake', '''
            const selected = () => ['btn-scan', 'btn-manual']
                .map((id) => page.el(id).getAttribute('aria-selected'));
            page.run("switchMode('manual')");
            const manual = selected();
            page.run("switchMode('scan')");
            const scan = selected();
            page.el('barcode-input').value = 'CEM-1';
            page.el('quantity-input').value = '1';
            page.run("confirmAndAddStock('scan')");
            const modal = page.el('confirmation-modal');
            const open = !modal.classList.contains('hidden');
            page.document.dispatch('keydown', {key: 'Escape'});
            return {manual, scan, open, closed: modal.classList.contains('hidden'),
                    sent: page.requests.length};
        ''')
        self.assertEqual(out['manual'], ['false', 'true'])
        self.assertEqual(out['scan'], ['true', 'false'])
        self.assertEqual((out['open'], out['closed'], out['sent']), (True, True, 0))
