"""Pantalla de la caja: lo que sirve Django y, con node, lo que hace en el navegador.

La lógica corre contra un DOM y un servidor de mentira (tests/js/pos_harness.js).
"""
import json
import re
import shutil
import subprocess
import tempfile
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path
from unittest import skipUnless

from django.conf import settings
from django.test import SimpleTestCase
from django.urls import reverse

from apps.inventory.units import UNIT_CHOICES
from apps.sales.test_cart import CartTestCase
from apps.users.models import Branch

D = Decimal
JS_DIR = settings.BASE_DIR / 'static' / 'js'
HARNESS = settings.BASE_DIR / 'tests' / 'js' / 'pos_harness.js'
SW_PATH = settings.BASE_DIR / 'static' / 'sw.js'
ORIGIN = 'http://caja.test'
needs_node = skipUnless(shutil.which('node'), 'node no está instalado')


def camel(name):
    first, *rest = name.split('-')
    return first + ''.join(part.capitalize() for part in rest)


class PageParser(HTMLParser):
    """Elementos con id (con su estado inicial) y scripts en orden."""

    def __init__(self, html):
        super().__init__()
        self.elements = []
        self.scripts = []  # (src, texto)
        self._script = None
        self._select = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'script' and attrs.get('type') != 'application/json':  # los datos no son código
            self._script = [attrs.get('src'), '']
        if tag == 'option' and self._select is not None:
            if self._select['value'] is None or 'selected' in attrs:
                self._select['value'] = attrs.get('value', '')
        if 'id' in attrs:
            element = {'id': attrs['id'], 'tag': tag, 'class': attrs.get('class', ''),
                       'value': attrs.get('value', ''),
                       'dataset': {camel(key[5:]): value for key, value in attrs.items()
                                   if key.startswith('data-')}}
            self.elements.append(element)
            if tag == 'select':
                element['value'] = None
                self._select = element

    def handle_data(self, data):
        if self._script is not None:
            self._script[1] += data

    def handle_endtag(self, tag):
        if tag == 'script' and self._script is not None:
            self.scripts.append(tuple(self._script))
            self._script = None
        if tag == 'select' and self._select is not None:
            self._select['value'] = self._select['value'] or ''
            self._select = None


def node(script, payload, *args):
    result = subprocess.run(
        ['node', '-e', script, *map(str, args)], input=json.dumps(payload),
        capture_output=True, text=True, encoding='utf-8', timeout=60,
    )
    if result.returncode != 0:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout)


def async_script(setup, body):
    return (
        'const harness = require(process.argv[1]);'
        'const input = JSON.parse(require("fs").readFileSync(0, "utf8"));'
        '(async () => { const data = input.data; const settle = harness.settle;'
        f'{setup} const out = await (async () => {{ {body} }})();'
        ' process.stdout.write(JSON.stringify(out ?? null), () => process.exit(0));'
        '})().catch((error) => { process.stderr.write(String(error.stack || error));'
        ' process.exit(1); });'
    )


class PageTestCase(CartTestCase):
    def page(self):
        response = self.client.get(reverse('sales:pos'))
        self.assertEqual(response.status_code, 200)
        return response.content.decode()


class PosPageTests(PageTestCase):
    @needs_node
    def test_inline_scripts_have_valid_syntax(self):
        scripts = [text for src, text in PageParser(self.page()).scripts if not src]
        self.assertGreaterEqual(len(scripts), 2)
        with tempfile.TemporaryDirectory() as folder:
            for index, text in enumerate(scripts):
                path = Path(folder) / f'inline_{index}.js'
                path.write_text(text, encoding='utf-8')
                result = subprocess.run(
                    ['node', '--check', str(path)], capture_output=True, text=True,
                    encoding='utf-8', timeout=60,
                )
                self.assertEqual(result.returncode, 0, result.stderr)

    @needs_node
    def test_static_scripts_have_valid_syntax(self):
        for path in (JS_DIR / 'pos-cart.js', JS_DIR / 'pos-offline.js', JS_DIR / 'pos-customer.js', SW_PATH):
            result = subprocess.run(
                ['node', '--check', str(path)], capture_output=True, text=True,
                encoding='utf-8', timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_scripts_load_in_order(self):
        sources = [src for src, _ in PageParser(self.page()).scripts if src]
        wanted = [f'/static/js/{name}' for name in
                  ('pos-math.js', 'pos-cart.js', 'pos-offline.js')]
        self.assertEqual([src for src in sources if src in wanted], wanted)

    def test_quick_create_offers_every_unit(self):
        html = self.page()
        for code, label in UNIT_CHOICES:
            self.assertInHTML(f'<option value="{code}">{label}</option>', html)

    def test_screen_is_ticket_then_list_then_keypad(self):
        html = self.page()
        order = [html.index(f'id="{name}"') for name in ('cart-panel', 'products-grid', 'line-modal')]
        self.assertEqual(order, sorted(order))
        self.assertEqual(html.count('onclick="keypadPress('), 12)
        self.assertNotIn('Peso / $ Monto', html)

    def test_each_product_is_one_row_with_its_price_and_unit(self):
        html = self.page()
        self.assertIn('/ kg', html)
        for product in (self.soda, self.ham):
            self.assertEqual(html.count(f'onclick="addProduct({product.id})"'), 1)
        self.assertNotIn(f'addProduct({self.soda.id}, 5)', html)
        self.assertIn(f'openPresentations({self.soda.id})', html)
        self.assertNotIn(f'openPresentations({self.ham.id})', html)

    def test_inactive_presentation_has_no_button(self):
        self.box.is_active = False
        self.box.save()
        self.assertNotIn('onclick="openPresentations(', self.page())

    def test_pay_button_ignores_the_second_click_of_a_double_click(self):
        self.assertIn('onclick="if (event.detail < 2) checkout()"', self.page())

    def test_product_text_is_escaped(self):
        self.make_product('</script><img src=x onerror=alert(1)>', D('1'), '1')
        self.assertNotIn('<img src=x', self.page())

    def test_cart_panel_lives_inside_the_new_shell(self):
        # El armazón nuevo ya no usa <aside>: el riel es un <nav> y el carrito es una <section>.
        html = self.page()
        self.assertEqual(html.count('<aside'), 0)
        self.assertEqual(html.count('id="rail"'), 1)
        self.assertRegex(html, r'<section id="cart-panel"')


@needs_node
class PosScreenTests(PageTestCase):
    def run_page(self, body, *, data=None, **options):
        """Abre la caja en node y ejecuta `body`, que tiene `pos`, `data` y `settle`."""
        html = self.page()
        start = html.index('<script src="/static/js/pos-math.js">')
        scripts = []
        for src, text in PageParser(html[start:html.index('</main>')]).scripts:
            if not src:
                scripts.append(text)
            elif Path(src).name.startswith('pos-'):
                scripts.append((JS_DIR / Path(src).name).read_text(encoding='utf-8'))
        ids = {'soda': self.soda.id, 'ham': self.ham.id, 'box': self.box.id}
        payload = {
            'elements': PageParser(html).elements,
            'scripts': scripts,
            'products': self.client.get(reverse('sales:api_products_cache')).json()['products'],
            'data': {**ids, **(data or {})},
            'branchId': self.branch.id,
            'storage': {'pos-line-tab': 'measure'},
            **options,
        }
        return node(
            async_script('const pos = await harness.createPos(input);', body),
            payload, HARNESS,
        )

    # En línea

    def test_scanning_a_piece_adds_one_and_shows_the_server_cart(self):
        out = self.run_page('''
            await pos.scan('soda-1');
            return {sent: pos.server.sent('add-to-cart'), cart: pos.cartText(),
                    total: pos.text('cart-total'), focus: pos.document.activeElement.id,
                    input: pos.el('barcode-scan').value, window: pos.visible('line-modal'),
                    pay: pos.el('checkout-btn').disabled};
        ''')
        self.assertEqual(
            out['sent'], [{'product_id': self.soda.id, 'sale_type': 'pos', 'quantity': 1}],
        )
        for text in ('Refresco', '$10.00', 'pza'):
            self.assertIn(text, out['cart'])
        self.assertEqual(out['total'], '$10.00')
        self.assertEqual((out['focus'], out['input']), ('barcode-scan', ''))
        self.assertEqual((out['window'], out['pay']), (False, False))

    def test_repeated_enter_and_scanner_repeat_add_once(self):
        out = self.run_page('''
            const input = pos.el('barcode-scan');
            pos.advance(1000);
            input.value = 'SODA-1';
            pos.enter();
            pos.enter();
            pos.enter('barcode-scan', {repeat: true});
            pos.advance(100);
            input.value = 'SODA-1';
            pos.enter();
            await settle();
            const first = pos.server.sent('add-to-cart').length;
            await pos.scan('SODA-1');
            return {first, second: pos.server.sent('add-to-cart').length,
                    lines: pos.server.lines.map((line) => line.quantity)};
        ''')
        self.assertEqual(out, {'first': 1, 'second': 2, 'lines': [2]})

    def test_scan_quantity_and_presentation_code(self):
        out = self.run_page('''
            pos.run('setScanQuantity(2)');
            await pos.scan('BOX-24');
            return {sent: pos.server.sent('add-to-cart'), cart: pos.cartText(),
                    window: pos.visible('line-modal')};
        ''')
        self.assertEqual(out['sent'], [{
            'product_id': self.soda.id, 'presentation_id': self.box.id, 'quantity': 2,
            'sale_type': 'pos',
        }])
        self.assertIn('2 × Caja 24', out['cart'])
        self.assertIn('$480.00', out['cart'])
        self.assertFalse(out['window'])

    def test_sale_by_amount(self):
        out = self.run_page('''
            await pos.scan('JAM-1');
            const opened = pos.visible('line-modal');
            const before = pos.server.sent('add-to-cart').length;
            pos.run("setLineTab('amount')");
            pos.type('line-input', '25');
            const preview = pos.text('line-preview') + ' | ' + pos.text('line-total');
            pos.submit();
            pos.submit();
            await settle();
            return {opened, before, preview, sent: pos.server.sent('add-to-cart'),
                    window: pos.visible('line-modal'), cart: pos.cartText(),
                    total: pos.text('cart-total'), tax: pos.text('cart-tax'),
                    subtotal: pos.text('cart-subtotal')};
        ''')
        self.assertTrue(out['opened'])
        self.assertEqual(out['before'], 0)
        self.assertEqual(out['preview'], '→ 0.139 kg | Se cobra: $25.00')
        self.assertEqual(
            out['sent'], [{'product_id': self.ham.id, 'sale_type': 'pos', 'amount': 25}],
        )
        self.assertFalse(out['window'])
        for text in ('Jamón', '0.139', 'kg', '$180.00', 'Por monto', '$25.00'):
            self.assertIn(text, out['cart'])
        self.assertEqual(
            (out['subtotal'], out['tax'], out['total']), ('$21.55', '$3.45', '$25.00'),
        )

    def test_weight_in_grams_and_in_kilos(self):
        out = self.run_page('''
            await pos.scan('JAM-1');
            pos.type('line-input', '250');
            const preview = pos.text('line-preview') + ' | ' + pos.text('line-total');
            pos.submit();
            await settle();
            await pos.scan('JAM-1');
            pos.el('line-units').button('kg').click();
            pos.type('line-input', '1,5');
            pos.submit();
            await settle();
            return {preview, sent: pos.server.sent('add-to-cart'), cart: pos.cartText()};
        ''')
        self.assertEqual(out['preview'], '→ 0.25 kg | Se cobra: $45.00')
        self.assertEqual([body['quantity'] for body in out['sent']], [0.25, 1.5])
        self.assertTrue(all('capture_unit' not in body for body in out['sent']))
        self.assertIn('$315.00', out['cart'])

    def test_window_rejects_bad_values_and_scanned_codes(self):
        out = self.run_page('''
            await pos.scan('JAM-1');
            const results = [];
            for (const value of ['', '0', 'abc', 'JAM-1', 'SODA-1', '99999999999999']) {
                pos.type('line-input', value);
                pos.submit();
                await settle();
                results.push([pos.text('line-error'), pos.visible('line-modal')]);
            }
            pos.run("setLineTab('amount')");
            pos.type('line-input', '0.05');
            pos.submit();
            await settle();
            results.push([pos.text('line-error'), pos.visible('line-modal')]);
            pos.document.dispatch('keydown', {key: 'Escape'});
            return {results, sent: pos.server.sent('add-to-cart').length,
                    window: pos.visible('line-modal')};
        ''')
        messages = ('válida', 'mayor que cero', 'válida', 'código', 'código', 'grande',
                    'no alcanza')
        for (error, visible), message in zip(out['results'], messages, strict=True):
            self.assertIn(message, error)
            self.assertTrue(visible)
        self.assertEqual((out['sent'], out['window']), (0, False))

    def test_choosing_a_presentation(self):
        sack = self.make_presentation(self.ham, name='Pieza entera', factor=D('3'))
        out = self.run_page('''
            pos.run(`openPresentations(${data.soda})`);
            const options = pos.text('line-options');
            const tabs = pos.visible('line-tabs');
            pos.el('line-options').button('Caja 24').click();
            const quantity = pos.el('line-input').value;
            const total = pos.text('line-total');
            pos.submit();
            await settle();
            pos.run(`addProduct(${data.ham})`);
            const hamTabs = pos.visible('line-tabs');
            pos.el('line-options').button('Pieza entera').click();
            const presentationTabs = pos.visible('line-tabs');
            pos.type('line-input', '1.5');
            pos.submit();
            const error = pos.text('line-error');
            pos.type('line-input', '1');
            pos.submit();
            await settle();
            return {options, tabs, quantity, total, hamTabs, presentationTabs, error,
                    sent: pos.server.sent('add-to-cart')};
        ''', data={'sack': sack.id})
        self.assertIn('Caja 24', out['options'])
        self.assertIn('pza', out['options'])
        self.assertEqual(
            (out['tabs'], out['quantity'], out['total']), (False, '1', 'Se cobra: $240.00'),
        )
        self.assertEqual((out['hamTabs'], out['presentationTabs']), (True, False))
        self.assertIn('enteras', out['error'])
        self.assertEqual(
            [(body['product_id'], body['presentation_id'], body['quantity'])
             for body in out['sent']],
            [(self.soda.id, self.box.id, 1), (self.ham.id, sack.id, 1)],
        )

    def test_piece_card_adds_directly(self):
        out = self.run_page('''
            pos.run(`addProduct(${data.soda})`);
            await settle();
            pos.run(`addProduct(${data.soda}, 10)`);
            await settle();
            return {sent: pos.server.sent('add-to-cart').map((body) => body.quantity),
                    window: pos.visible('line-modal')};
        ''')
        self.assertEqual(out, {'sent': [1, 10], 'window': False})

    def test_server_error_when_adding_is_shown(self):
        out = self.run_page('''
            pos.server.fail('add-to-cart',
                {status: 400, body: {error: 'Stock insuficiente. Disponible: 0'}});
            await pos.scan('SODA-1');
            const stock = pos.text('scan-feedback');
            pos.server.fail('add-to-cart', 'html');
            await pos.scan('SODA-1');
            const session = pos.text('scan-feedback');
            pos.server.fail('add-to-cart', 'network');
            await pos.scan('SODA-1');
            return {stock, session, network: pos.text('scan-feedback'),
                    cart: pos.cartText()};
        ''')
        self.assertEqual(out['stock'], 'Stock insuficiente. Disponible: 0')
        self.assertIn('sesión', out['session'])
        self.assertIn('conexión', out['network'])
        self.assertIn('vacía', out['cart'])

    def test_unknown_code_asks_the_server(self):
        extra = {
            'id': 800, 'name': 'Nuevo', 'sku': 'N-1', 'barcode': 'NUEVO-1', 'price': 5,
            'wholesale_price': 4.5, 'tax_rate': 0, 'is_taxable': False, 'base_unit': 'pza',
            'allows_decimals': False, 'presentations': [],
        }
        out = self.run_page('''
            pos.server.newProducts.push(data.extra);
            await pos.scan('NUEVO-1');
            const added = pos.server.sent('add-to-cart');
            pos.server.fail('scan-product', {status: 400, body: {error: 'Código vacío'}});
            await pos.scan('OTRO');
            return {added, feedback: pos.text('scan-feedback'),
                    quick: pos.visible('quick-create-modal')};
        ''', data={'extra': extra})
        self.assertEqual(out['added'][0]['product_id'], 800)
        self.assertEqual((out['feedback'], out['quick']), ('Código vacío', False))

    def test_camera_detections_add_once(self):
        out = self.run_page('''
            pos.run('toggleCamera()');
            await settle();
            const detect = pos.scanner.detect;
            pos.advance(1000);
            detect('SODA-1');
            pos.advance(1000);
            detect('SODA-1');
            await settle();
            return {sent: pos.server.sent('add-to-cart').length,
                    stopped: pos.scanner.stopped, camera: pos.visible('camera-reader')};
        ''')
        self.assertEqual(out, {'sent': 1, 'stopped': 1, 'camera': False})

    def test_cart_buttons_online(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            for (const label of ['+5', '+10', '+1', '−']) {
                pos.el('cart-items').button(label).click();
                await settle();
            }
            const quantity = pos.el('cart-items').inputs()[0].value;
            pos.el('cart-items').button('Quitar').click();
            await settle();
            return {quantity, updates: pos.server.sent('update-item-quantity'),
                    removes: pos.server.sent('remove-from-cart').length,
                    cart: pos.cartText(), pay: pos.el('checkout-btn').disabled,
                    focus: pos.document.activeElement.id};
        ''')
        self.assertEqual(out['quantity'], '16')
        self.assertEqual([body['delta'] for body in out['updates']], [5, 10, 1, -1])
        self.assertEqual((out['removes'], out['pay']), (1, True))
        self.assertEqual(out['focus'], 'barcode-scan')

    def test_weight_line_has_no_step_buttons_and_is_edited_by_typing(self):
        out = self.run_page('''
            await pos.scan('JAM-1');
            pos.run("setLineTab('amount')");
            pos.type('line-input', '25');
            pos.submit();
            await settle();
            const buttons = pos.el('cart-items')
                .findAll((element) => element.tagName === 'BUTTON')
                .map((element) => element.textContent);
            const input = pos.el('cart-items').inputs()[0];
            pos.change(input, '0.139');
            await settle();
            const same = pos.server.sent('update-item-quantity').length;
            pos.change(pos.el('cart-items').inputs()[0], '0,5');
            await settle();
            return {buttons, same, updates: pos.server.sent('update-item-quantity'),
                    cart: pos.cartText()};
        ''')
        self.assertEqual(out['buttons'], ['Quitar'])
        self.assertEqual(out['same'], 0)
        self.assertEqual(out['updates'][0]['quantity'], 0.5)
        self.assertIn('$90.00', out['cart'])
        self.assertNotIn('Por monto', out['cart'])

    def test_payment_buttons_and_clearing_the_sale_online(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            pos.run('fillPaidAmount()');
            const exact = pos.el('amount-paid').value;
            pos.run('addPaidAmount(100)');
            const change = [pos.el('amount-paid').value, pos.text('change-amount'),
                            pos.visible('change-display')];
            pos.window.confirmAnswer = false;
            pos.run('clearCart()');
            await settle();
            const kept = pos.server.sent('clear-cart').length;
            pos.window.confirmAnswer = true;
            pos.run('clearCart()');
            await settle();
            return {exact, change, kept, sent: pos.server.sent('clear-cart').length,
                    cart: pos.cartText(), total: pos.text('cart-total'),
                    paid: pos.el('amount-paid').value};
        ''')
        self.assertEqual(out['exact'], '10.00')
        self.assertEqual(out['change'], ['110.00', '100.00', True])
        self.assertEqual((out['kept'], out['sent']), (0, 1))
        self.assertIn('vacía', out['cart'])
        self.assertEqual((out['total'], out['paid']), ('$0.00', '0'))

    def test_checkout_is_sent_once_and_opens_the_ticket(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            await pos.scan('SODA-1');
            pos.el('amount-paid').value = '50';
            const release = pos.server.hold('checkout');
            pos.run('checkout(); checkout();');
            await settle();
            pos.run('checkout()');
            const busy = pos.el('checkout-btn').disabled;
            release();
            await settle();
            return {sent: pos.server.sent('checkout'), busy, cart: pos.cartText(),
                    tickets: pos.printed.map((win) => win.url),
                    paid: pos.el('amount-paid').value,
                    button: pos.text('checkout-btn'),
                    focus: pos.document.activeElement.id};
        ''')
        self.assertEqual(out['sent'], [{
            'payment_method': 'cash', 'amount_paid': 50, 'sale_type': 'pos',
            'customer_id': '',
        }])
        self.assertTrue(out['busy'])
        # La página del ticket se imprime sola; lo que dice se prueba en test_ticket.
        self.assertEqual(out['tickets'], ['/sales/ticket/1/?print=1'])
        self.assertIn('vacía', out['cart'])
        self.assertEqual((out['paid'], out['focus']), ('0', 'barcode-scan'))

    # Cliente de la venta

    CUSTOMERS = [
        {'id': 7, 'name': 'Ana López', 'phone': '722 555 0101', 'segment': 'Mayoreo', 'last': 'hace 3 días'},
        {'id': 8, 'name': 'Anselmo', 'phone': '', 'segment': '', 'last': 'sin compras'},
    ]

    def test_customer_search_waits_for_a_pause_and_asks_once(self):
        out = self.run_page('''
            const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
            pos.type('customer-input', 'a');
            await wait(260);
            const short = pos.server.sent('search').length;
            for (const text of ['an', 'ana', 'ana ']) pos.type('customer-input', text);
            await wait(260);
            await settle();
            const options = pos.el('customer-list').children.map((node) => node.textContent);
            return {short, sent: pos.server.sent('search'), options,
                    open: pos.visible('customer-list'),
                    expanded: pos.el('customer-input').getAttribute('aria-expanded')};
        ''', customers=self.CUSTOMERS)
        self.assertEqual(out['short'], 0)
        self.assertEqual(out['sent'], [{'q': 'ana'}])
        self.assertEqual(len(out['options']), 2)
        self.assertIn('Ana López', out['options'][0])
        self.assertIn('722 555 0101 · hace 3 días · Mayoreo', out['options'][0])
        self.assertIn('Nuevo cliente «ana»', out['options'][1])
        self.assertEqual((out['open'], out['expanded']), (True, 'true'))

    def test_customer_is_chosen_with_the_keyboard_and_goes_with_the_sale(self):
        out = self.run_page('''
            const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
            await pos.scan('SODA-1');
            pos.type('customer-input', 'an');
            await wait(260);
            await settle();
            const input = pos.el('customer-input');
            input.dispatch('keydown', {key: 'ArrowDown'});
            const active = input.getAttribute('aria-activedescendant');
            input.dispatch('keydown', {key: 'Enter'});
            const chip = {shown: pos.visible('customer-chip'), name: pos.text('customer-chip-name'),
                          finder: pos.visible('customer-finder'), list: pos.visible('customer-list')};
            const focus = pos.document.activeElement.id;
            pos.el('amount-paid').value = '50';
            pos.run('checkout()');
            await settle();
            return {active, chip, focus, sent: pos.server.sent('checkout'),
                    after: {shown: pos.visible('customer-chip'), finder: pos.visible('customer-finder')}};
        ''', customers=self.CUSTOMERS)
        self.assertEqual(out['active'], 'customer-opt-0')
        self.assertEqual(out['chip'], {'shown': True, 'name': 'Ana López', 'finder': False, 'list': False})
        self.assertEqual(out['focus'], 'barcode-scan')
        self.assertEqual(out['sent'][0]['customer_id'], '7')
        self.assertNotIn('new_customer', out['sent'][0])
        self.assertEqual(out['after'], {'shown': False, 'finder': True})

    def test_removing_the_customer_sells_to_the_general_public(self):
        out = self.run_page('''
            const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
            pos.type('customer-input', 'ana');
            await wait(260);
            await settle();
            pos.el('customer-list').children[0].click();
            const chosen = pos.run('PosCustomer.payloadOf({chosen: {id: 7}, draft: null})');
            pos.el('customer-remove').click();
            await settle();
            await pos.scan('SODA-1');
            pos.run('checkout()');
            await settle();
            return {chosen, sent: pos.server.sent('checkout'), finder: pos.visible('customer-finder')};
        ''', customers=self.CUSTOMERS)
        self.assertEqual(out['chosen'], {'customer_id': '7'})
        self.assertEqual(out['sent'][0]['customer_id'], '')
        self.assertTrue(out['finder'])

    def test_escape_closes_the_list_and_a_late_answer_does_not_reopen_it(self):
        out = self.run_page('''
            const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
            pos.type('customer-input', 'ana');
            await wait(260);
            await settle();
            const opened = pos.visible('customer-list');
            const escape = pos.el('customer-input').dispatch('keydown', {key: 'Escape'});
            const closed = !pos.visible('customer-list');
            const release = pos.server.hold('search');
            pos.type('customer-input', 'anse');
            await wait(260);
            pos.type('customer-input', '');
            release();
            await settle();
            return {opened, closed, prevented: escape.defaultPrevented, late: pos.visible('customer-list')};
        ''', customers=self.CUSTOMERS)
        self.assertEqual((out['opened'], out['closed'], out['prevented']), (True, True, True))
        self.assertFalse(out['late'])

    def test_search_failure_says_so_and_the_sale_can_still_go(self):
        out = self.run_page('''
            const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
            pos.server.fail('search', 'network');
            pos.type('customer-input', 'ana');
            await wait(260);
            await settle();
            return {text: pos.text('customer-list'), status: pos.text('customer-status'),
                    payload: pos.run('posCustomer.payload()')};
        ''', customers=self.CUSTOMERS)
        self.assertIn('No se pudo buscar', out['text'])
        self.assertIn('No se pudo buscar', out['status'])
        self.assertEqual(out['payload'], {'customer_id': ''})

    def test_new_customer_form_checks_name_and_phone_then_goes_with_the_sale(self):
        out = self.run_page('''
            const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
            await pos.scan('SODA-1');
            pos.type('customer-input', 'Doña Lupe');
            await wait(260);
            await settle();
            const rows = pos.el('customer-list').children;
            rows[rows.length - 1].click();
            const opened = {form: pos.visible('customer-new'), finder: pos.visible('customer-finder'),
                            name: pos.el('customer-new-name').value, focus: pos.document.activeElement.id};
            pos.el('customer-new-name').value = '   ';
            pos.el('customer-new').dispatch('submit');
            const noName = {error: pos.text('customer-new-error'), shown: pos.visible('customer-new-error'),
                            form: pos.visible('customer-new')};
            pos.el('customer-new-name').value = ' Doña   Lupe ';
            pos.el('customer-new-phone').value = '123';
            pos.el('customer-new').dispatch('submit');
            const badPhone = pos.text('customer-new-error');
            pos.el('customer-new-phone').value = '(722) 555-0101';
            pos.el('customer-new').dispatch('submit');
            const chip = {name: pos.text('customer-chip-name'), form: pos.visible('customer-new'),
                          focus: pos.document.activeElement.id};
            pos.el('amount-paid').value = '50';
            pos.run('checkout()');
            await settle();
            return {opened, noName, badPhone, chip, sent: pos.server.sent('checkout')};
        ''', customers=self.CUSTOMERS)
        self.assertEqual(out['opened'], {'form': True, 'finder': False, 'name': 'Doña Lupe',
                                         'focus': 'customer-new-phone'})
        self.assertEqual(out['noName'], {'error': 'Escribe el nombre para usarlo.', 'shown': True, 'form': True})
        self.assertIn('10 a 15 dígitos', out['badPhone'])
        self.assertEqual(out['chip'], {'name': 'Doña Lupe (nuevo)', 'form': False, 'focus': 'barcode-scan'})
        self.assertEqual(out['sent'][0]['new_customer'], {'name': 'Doña Lupe', 'phone': '(722) 555-0101'})
        self.assertNotIn('customer_id', out['sent'][0])

    def test_scanner_does_not_take_the_focus_from_someone_typing_a_customer(self):
        out = self.run_page('''
            const input = pos.el('customer-input');
            input.focus();
            pos.type('customer-input', 'an');
            pos.run('focusScanner()');
            const typing = pos.document.activeElement.id;
            pos.type('customer-input', '');
            pos.run('focusScanner()');
            return {typing, empty: pos.document.activeElement.id};
        ''')
        self.assertEqual((out['typing'], out['empty']), ('customer-input', 'barcode-scan'))

    def test_a_typed_phone_fills_the_phone_of_the_new_customer(self):
        out = self.run_page('''
            const prefill = (text) => pos.run(`PosCustomer.prefill(${JSON.stringify(text)})`);
            return {phone: prefill('722 555 0101'), name: prefill('Luis 2'), plus: prefill('+52 722')};
        ''')
        self.assertEqual(out['phone'], {'name': '', 'phone': '722 555 0101'})
        self.assertEqual(out['name'], {'name': 'Luis 2', 'phone': ''})
        self.assertEqual(out['plus'], {'name': '', 'phone': '+52 722'})

    def test_product_text_is_never_read_as_html(self):
        name = '<img src=x onerror=alert(1)>"\''
        self.make_product(name, D('5'), '5', barcode='XSS-1')
        out = self.run_page('''
            await pos.scan('XSS-1');
            const cart = pos.cartText();
            const feedback = pos.text('scan-feedback');
            pos.run('checkout()');
            await settle();
            return {cart, feedback, html: pos.document.htmlWrites};
        ''')
        self.assertIn(name, out['cart'])
        self.assertIn(name, out['feedback'])
        self.assertFalse([html for html in out['html'] if '<img' in html])

    def test_payment_waits_for_the_quantity_being_typed(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            const release = pos.server.hold('update-item-quantity');
            pos.change(pos.el('cart-items').inputs()[0], '3');
            pos.run('checkout()');
            await settle();
            const early = pos.server.sent('checkout').length;
            release();
            await settle();
            return {early, quantity: pos.server.sales[0].lines[0].quantity,
                    tickets: pos.printed.length};
        ''')
        self.assertEqual((out['early'], out['quantity']), (0, 3))
        self.assertEqual(out['tickets'], 1)

    def test_a_blocked_ticket_window_is_announced(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            pos.window.open = () => null;
            pos.run('checkout()');
            await settle();
            return pos.text('scan-feedback');
        ''')
        self.assertIn('bloqueó el ticket', out)

    def test_rejected_quantity_stops_the_payment(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            pos.server.fail('update-item-quantity',
                {status: 400, body: {error: 'Stock insuficiente. Disponible: 100'}});
            pos.change(pos.el('cart-items').inputs()[0], '500');
            pos.run('checkout()');
            await settle();
            const rejected = [pos.server.sent('checkout').length, pos.text('scan-feedback'),
                              pos.el('cart-items').inputs()[0].value];
            pos.change(pos.el('cart-items').inputs()[0], 'abc');
            pos.run('checkout()');
            await settle();
            const invalid = [pos.server.sent('checkout').length, pos.text('scan-feedback'),
                             pos.el('cart-items').inputs()[0].value];
            pos.run('checkout()');
            await settle();
            return {rejected, invalid, paid: pos.server.sales[0].lines[0].quantity};
        ''')
        self.assertEqual(out['rejected'][0], 0)
        self.assertIn('Stock insuficiente', out['rejected'][1])
        self.assertIn('vuelve a pulsar Cobrar', out['rejected'][1])
        self.assertEqual(out['rejected'][2], '1')
        self.assertEqual(out['invalid'][0], 0)
        self.assertIn('válida', out['invalid'][1])
        self.assertEqual((out['invalid'][2], out['paid']), ('1', 1))

    def test_rejected_scan_stops_the_payment_that_was_waiting_for_it(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            const release = pos.server.hold('add-to-cart');
            pos.server.fail('add-to-cart',
                {status: 400, body: {error: 'Stock insuficiente. Disponible: 0'}});
            await pos.scan('BOX-24');
            pos.run('checkout()');
            release();
            await settle();
            const blocked = [pos.server.sent('checkout').length,
                             pos.text('scan-feedback')];
            pos.run('checkout()');
            await settle();
            return {blocked, sent: pos.server.sent('checkout').length};
        ''')
        self.assertEqual(out['blocked'][0], 0)
        self.assertIn('Stock insuficiente', out['blocked'][1])
        self.assertIn('vuelve a pulsar Cobrar', out['blocked'][1])
        self.assertEqual(out['sent'], 1)

    def test_every_inline_handler_exists(self):
        names = set()
        for handler in re.findall(r' on(?:click|change|input)="([^"]*)"', self.page()):
            names.update(re.findall(r'(?<![.\w])([A-Za-z_]\w*)\(', handler))
        names.discard('if')
        self.assertIn('checkout', names)
        missing = self.run_page('''
            return data.names.filter((name) => typeof pos.window[name] !== 'function');
        ''', data={'names': sorted(names)})
        self.assertEqual(missing, [])

    def test_employee_sees_the_unknown_code_window_without_quick_create(self):
        self.client.force_login(self.make_user('cajero', 'employee'))
        out = self.run_page('''
            await pos.scan('SODA-1');
            await pos.scan('DESCONOCIDO');
            const opened = pos.visible('quick-create-modal');
            pos.run('closeQuickCreate()');
            return {opened, closed: !pos.visible('quick-create-modal'),
                    added: pos.server.sent('add-to-cart').length};
        ''')
        self.assertEqual(out, {'opened': True, 'closed': True, 'added': 1})

    def test_checkout_error_keeps_the_cart(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            pos.server.fail('checkout',
                {status: 400, body: {error: 'Pago insuficiente. Faltan $5.00'}});
            pos.run('checkout()');
            await settle();
            return {feedback: pos.text('scan-feedback'), cart: pos.cartText(),
                    receipts: pos.printed.length, busy: pos.el('checkout-btn').disabled};
        ''')
        self.assertEqual(out['feedback'], 'Pago insuficiente. Faltan $5.00')
        self.assertIn('Refresco', out['cart'])
        self.assertEqual((out['receipts'], out['busy']), (0, False))

    def test_checkout_without_answer_is_not_charged_again_offline(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            pos.server.fail('checkout', 'lost');
            pos.server.fail('get-cart', 'network');
            pos.run('checkout()');
            await settle();
            const warning = pos.text('scan-feedback');
            await pos.setOnline(false);
            const offline = pos.cartText();
            pos.run('checkout()');
            await settle();
            const queued = pos.pending().length;
            await pos.setOnline(true);
            return {warning, offline, queued, cart: pos.cartText(),
                    sales: pos.server.sales.length};
        ''')
        self.assertIn('historial', out['warning'])
        self.assertIn('vacía', out['offline'])
        self.assertEqual((out['queued'], out['sales']), (0, 1))
        self.assertIn('vacía', out['cart'])

    def test_unanswered_checkout_is_not_copied_even_if_the_cart_can_be_read(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            pos.server.fail('checkout', 'network');
            pos.run('checkout()');
            await settle();
            const online = [pos.cartText(), pos.text('scan-feedback')];
            await pos.setOnline(false);
            const offline = [pos.cartText(), pos.text('scan-feedback')];
            await pos.setOnline(true);
            return {online, offline, back: pos.cartText(), lines: pos.server.lines.length};
        ''')
        self.assertIn('Refresco', out['online'][0])
        self.assertIn('historial', out['online'][1])
        self.assertIn('vacía', out['offline'][0])
        self.assertIn('sin respuesta', out['offline'][1])
        # El servidor no la registró: sigue allá para que el cajero decida.
        self.assertIn('Refresco', out['back'])
        self.assertEqual(out['lines'], 1)

    def test_sale_confirmed_after_an_unanswered_checkout_is_copied_offline(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            pos.server.fail('checkout', 'network');
            pos.run('checkout()');
            await settle();
            await pos.scan('SODA-1');
            await pos.setOnline(false);
            return pos.el('cart-items').inputs().map((input) => input.value);
        ''')
        self.assertEqual(out, ['2'])

    def test_unconfirmed_add_is_not_charged_twice(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            pos.server.fail('add-to-cart', 'lost');
            pos.server.fail('get-cart', 'network');
            await pos.scan('BOX-24');
            await pos.setOnline(false);
            await pos.scan('BOX-24');
            pos.run('checkout()');
            await settle();
            await pos.setOnline(true);
            return {synced: pos.server.synced.map((sale) => sale.items),
                    lines: pos.server.lines.length, cart: pos.cartText()};
        ''')
        self.assertEqual(out['synced'], [[
            {'product_id': self.soda.id, 'quantity': 1, 'sale_type': 'pos'},
            {'product_id': self.soda.id, 'presentation_id': self.box.id, 'quantity': 1,
             'sale_type': 'pos'},
        ]])
        self.assertEqual(out['lines'], 0)
        self.assertIn('vacía', out['cart'])

    def test_scanned_code_typed_into_a_cart_quantity_is_rejected(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            pos.change(pos.el('cart-items').inputs()[0], 'SODA-1');
            await settle();
            return [pos.text('scan-feedback'), pos.el('cart-items').inputs()[0].value,
                    pos.server.sent('update-item-quantity').length];
        ''')
        self.assertIn('código', out[0])
        self.assertEqual(out[1:], ['1', 0])

    def test_retry_without_connection_says_so(self):
        out = self.run_page('''
            pos.run('retrySync()');
            await settle();
            return [pos.text('scan-feedback'), pos.server.requests.length];
        ''', online=False)
        self.assertIn('conexión', out[0])
        self.assertEqual(out[1], 0)

    # Sin conexión

    def test_offline_scans_do_not_double(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            await pos.scan('SODA-1');
            const two = pos.el('cart-items').inputs().map((input) => input.value);
            pos.run(`addProduct(${data.soda}, 1)`);
            await settle();
            return {two, three: pos.el('cart-items').inputs().map((input) => input.value),
                    total: pos.text('cart-total'), requests: pos.server.requests.length,
                    status: pos.text('offline-status')};
        ''', online=False)
        self.assertEqual((out['two'], out['three']), (['2'], ['3']))
        self.assertEqual((out['total'], out['requests']), ('$30.00', 0))
        self.assertIn('Sin conexión', out['status'])

    def test_offline_sale_is_queued_once_with_the_contract(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            await pos.scan('SODA-1');
            await pos.scan('BOX-24');
            await pos.scan('JAM-1');
            pos.run("setLineTab('amount')");
            pos.type('line-input', '25');
            pos.submit();
            await settle();
            const shown = pos.text('cart-total');
            pos.el('amount-paid').value = '500';
            pos.el('payment-method').value = 'card_debit';
            pos.run('checkout(); checkout();');
            await settle();
            pos.run('checkout()');
            await settle();
            return {shown, pending: pos.pending(), cart: pos.cartText(),
                    badge: pos.text('pending-badge'), requests: pos.server.requests.length};
        ''', online=False)
        self.assertEqual(out['shown'], '$285.00')
        self.assertEqual(len(out['pending']), 1)
        sale = out['pending'][0]
        self.assertTrue(sale.pop('offline_id').startswith('offline_'))
        self.assertTrue(sale.pop('created_at'))
        self.assertEqual(sale, {
            'items': [
                {'product_id': self.soda.id, 'quantity': 2, 'sale_type': 'pos'},
                {'product_id': self.soda.id, 'presentation_id': self.box.id, 'quantity': 1,
                 'sale_type': 'pos'},
                {'product_id': self.ham.id, 'quantity': 0.139, 'amount': 25,
                 'sale_type': 'pos'},
            ],
            'payment_method': 'card_debit', 'amount_paid': 500, 'change': 215,
            'sale_type': 'pos', 'charged_total': 285,
            'branch_id': self.branch.id, 'branch_name': 'Matriz',
        })
        self.assertIn('vacía', out['cart'])
        self.assertIn('1 venta', out['badge'])
        self.assertEqual(out['requests'], 0)

    def test_offline_payment_rules(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            pos.el('amount-paid').value = '4';
            pos.run('checkout()');
            await settle();
            const short = [pos.pending().length, pos.text('scan-feedback')];
            pos.el('amount-paid').value = '0';
            pos.indexedDB.options.failWrites = true;
            pos.run('checkout()');
            await settle();
            const broken = [pos.pending().length, pos.text('scan-feedback'), pos.cartText()];
            pos.indexedDB.options.failWrites = false;
            pos.run('checkout()');
            await settle();
            return {short, broken, sale: pos.pending()[0]};
        ''', online=False)
        self.assertEqual(out['short'][0], 0)
        self.assertIn('Faltan $6.00', out['short'][1])
        self.assertEqual(out['broken'][0], 0)
        self.assertIn('No se pudo guardar', out['broken'][1])
        self.assertIn('Refresco', out['broken'][2])
        self.assertEqual((out['sale']['amount_paid'], out['sale']['change']), (10, 0))

    def test_offline_cart_editing(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            pos.change(pos.el('cart-items').inputs()[0], '3');
            await settle();
            const typed = pos.text('cart-total');
            pos.el('cart-items').button('+5').click();
            await settle();
            const stepped = pos.el('cart-items').inputs()[0].value;
            pos.change(pos.el('cart-items').inputs()[0], '1');
            await settle();
            pos.el('cart-items').button('−').click();
            await settle();
            const removed = pos.cartText();
            await pos.scan('SODA-1');
            pos.el('cart-items').button('Quitar').click();
            await settle();
            await pos.scan('SODA-1');
            pos.window.confirmAnswer = false;
            pos.run('clearCart()');
            await settle();
            const kept = pos.cartText();
            pos.window.confirmAnswer = true;
            pos.run('clearCart()');
            await settle();
            return {typed, stepped, removed, kept, cleared: pos.cartText()};
        ''', online=False)
        self.assertEqual((out['typed'], out['stepped']), ('$30.00', '8'))
        self.assertIn('vacía', out['removed'])
        self.assertIn('Refresco', out['kept'])
        self.assertIn('vacía', out['cleared'])

    def test_changing_the_mode_offline_does_not_reprice_the_cart(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            await pos.scan('SODA-1');
            await pos.scan('JAM-1');
            pos.run("setLineTab('amount')");
            pos.type('line-input', '25');
            pos.submit();
            await settle();
            pos.run("setSaleType('wholesale')");
            await settle();
            const toggled = [pos.text('cart-total'), pos.cartText(),
                             pos.text('scan-feedback')];
            await pos.scan('BOX-24');
            const total = pos.text('cart-total');
            pos.run('checkout()');
            await settle();
            return {toggled, total, sale: pos.pending()[0]};
        ''', online=False)
        self.assertEqual(out['toggled'][0], '$45.00')
        self.assertIn('2 pza x $10.00', out['toggled'][1])
        self.assertIn('mayoreo', out['toggled'][2])
        self.assertEqual(out['total'], '$261.00')
        self.assertEqual(
            [item['sale_type'] for item in out['sale']['items']],
            ['pos', 'pos', 'wholesale'],
        )
        self.assertEqual(
            (out['sale']['sale_type'], out['sale']['charged_total']), ('wholesale', 261),
        )

    def test_lines_copied_offline_keep_the_mode_they_were_added_with(self):
        out = self.run_page('''
            pos.run("setSaleType('wholesale')");
            await pos.scan('SODA-1');
            pos.run("setSaleType('pos')");
            await pos.scan('JAM-1');
            pos.el('line-units').button('kg').click();
            pos.type('line-input', '1');
            pos.submit();
            await settle();
            const online = pos.text('cart-total');
            await pos.setOnline(false);
            const offline = [pos.text('cart-total'), pos.text('scan-feedback')];
            pos.run('checkout()');
            await settle();
            return {online, offline, sale: pos.pending()[0]};
        ''')
        self.assertEqual((out['online'], out['offline'][0]), ('$189.00', '$189.00'))
        self.assertNotIn('total cambió', out['offline'][1])
        self.assertEqual(
            [item['sale_type'] for item in out['sale']['items']], ['wholesale', 'pos'],
        )
        self.assertEqual(out['sale']['charged_total'], 189)

    def test_losing_the_connection_keeps_the_sale_and_it_is_charged_once(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            await pos.setOnline(false);
            const kept = pos.cartText();
            await pos.scan('SODA-1');
            const quantity = pos.el('cart-items').inputs().map((input) => input.value);
            pos.run('checkout()');
            await settle();
            const before = pos.server.requests.length;
            await pos.setOnline(true);
            const after = pos.server.paths().slice(before);
            return {kept, quantity, after, synced: pos.server.synced,
                    online: pos.server.sales.length, lines: pos.server.lines.length,
                    cart: pos.cartText(), pending: pos.pending().length,
                    flag: pos.storage.getItem('pos-discard-server-cart')};
        ''')
        self.assertIn('Refresco', out['kept'])
        self.assertEqual(out['quantity'], ['2'])
        self.assertLess(out['after'].index('clear-cart'), out['after'].index('get-cart'))
        self.assertEqual(
            [sale['items'] for sale in out['synced']],
            [[{'product_id': self.soda.id, 'quantity': 2, 'sale_type': 'pos'}]],
        )
        self.assertEqual((out['online'], out['lines'], out['pending']), (0, 0, 0))
        self.assertIn('vacía', out['cart'])
        self.assertIsNone(out['flag'])

    def test_connection_back_in_the_middle_of_a_sale(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            await pos.setOnline(true);
            const notice = pos.visible('local-sale-notice');
            await pos.scan('SODA-1');
            const quantity = pos.el('cart-items').inputs().map((input) => input.value);
            const adds = pos.server.sent('add-to-cart').length;
            pos.run('checkout()');
            await settle();
            const synced = pos.server.synced.map((sale) => sale.items);
            await pos.scan('SODA-1');
            return {notice, quantity, adds, synced, pending: pos.pending().length,
                    after: pos.server.sent('add-to-cart').length,
                    hidden: !pos.visible('local-sale-notice'),
                    checkouts: pos.server.sent('checkout').length};
        ''', online=False)
        self.assertEqual((out['notice'], out['quantity'], out['adds']), (True, ['2'], 0))
        self.assertEqual(out['synced'], [[
            {'product_id': self.soda.id, 'quantity': 2, 'sale_type': 'pos'},
        ]])
        self.assertEqual(
            (out['pending'], out['after'], out['hidden'], out['checkouts']),
            (0, 1, True, 0),
        )

    def test_old_server_cart_is_not_shown_until_it_is_discarded(self):
        line = {
            'id': 77, 'product_id': self.soda.id, 'presentation_id': None,
            'product_name': 'Refresco', 'quantity': 4, 'unit_label': 'pza',
            'allows_decimals': False, 'unit_price': 10, 'subtotal': 34.48,
            'tax_amount': 5.52, 'total': 40, 'requested_amount': None,
        }
        out = self.run_page('''
            const first = pos.cartText();
            await pos.scan('SODA-1');
            return {first, then: pos.cartText(), lines: pos.server.lines.map((l) => l.quantity),
                    flag: pos.storage.getItem('pos-discard-server-cart')};
        ''', cart=[line], storage={'pos-discard-server-cart': '1'},
            script={'clear-cart': ['network']})
        self.assertNotIn('Refresco', out['first'])
        self.assertIn('Refresco', out['then'])
        self.assertEqual((out['lines'], out['flag']), ([1], None))

    # Ventas pendientes

    def legacy_sale(self, **fields):
        return {
            'offline_id': 'offline_1_vieja', 'created_at': '2026-11-30T18:00:00.000Z',
            'items': [{'product_id': self.soda.id, 'quantity': 2}],
            'payment_method': 'cash', 'amount_paid': 20, 'change': 0, 'sale_type': 'pos',
            **fields,
        }

    def test_failed_sync_is_shown_until_it_succeeds(self):
        sale = self.legacy_sale()
        out = self.run_page('''
            const panel = [pos.visible('sync-errors'), pos.text('sync-errors-list')];
            const stored = pos.pending();
            pos.server.syncErrors = {};
            pos.run('syncPending()');
            await settle();
            return {panel, stored, sent: pos.server.sent('sync-offline'),
                    pending: pos.pending(), visible: pos.visible('sync-errors'),
                    badge: pos.visible('pending-badge')};
        ''', pendingSales=[sale],
            syncErrors={'offline_1_vieja': 'Stock insuficiente de Refresco.'})
        self.assertTrue(out['panel'][0])
        self.assertIn('Stock insuficiente de Refresco.', out['panel'][1])
        self.assertIn('$20.00', out['panel'][1])
        self.assertEqual(out['stored'][0]['last_error'], 'Stock insuficiente de Refresco.')
        # La venta de la caja anterior se envía tal como estaba, también al reintentar.
        self.assertEqual(out['sent'], [{'sales': [sale]}, {'sales': [sale]}])
        self.assertEqual((out['pending'], out['visible'], out['badge']), ([], False, False))

    def test_sync_with_expired_session_keeps_the_sales(self):
        out = self.run_page('''
            return {panel: pos.text('sync-errors-list'),
                    visible: pos.visible('sync-errors'),
                    pending: pos.pending().length, badge: pos.text('pending-badge')};
        ''', pendingSales=[self.legacy_sale()], script={'sync-offline': ['html']})
        self.assertTrue(out['visible'])
        self.assertIn('sesión', out['panel'])
        self.assertEqual(out['pending'], 1)
        self.assertIn('1 venta', out['badge'])

    def test_sync_rejected_by_the_server(self):
        out = self.run_page('''
            return {panel: pos.text('sync-errors-list'), pending: pos.pending().length};
        ''', pendingSales=[self.legacy_sale()],
            script={'sync-offline': [{'status': 400, 'body': {'error': 'No válidas.'}}]})
        self.assertIn('No válidas.', out['panel'])
        self.assertEqual(out['pending'], 1)

    def test_pending_sales_are_listed_when_the_page_opens_offline(self):
        sale = self.legacy_sale(
            items=[{'product_id': self.soda.id, 'presentation_id': self.box.id,
                    'quantity': 1}],
            amount_paid=240, last_error='Stock insuficiente.')
        out = self.run_page('''
            return [pos.visible('pending-badge'), pos.visible('sync-errors'),
                    pos.text('sync-errors-list'), pos.pending().length];
        ''', online=False, pendingSales=[sale])
        self.assertEqual((out[0], out[1], out[3]), (True, True, 1))
        for text in ('Caja 24', 'Refresco', '$240.00', 'Stock insuficiente.'):
            self.assertIn(text, out[2])

    def test_change_stays_visible_when_a_local_sale_syncs_at_once(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            await pos.setOnline(true);
            pos.el('amount-paid').value = '50';
            pos.run('checkout()');
            await settle();
            return [pos.text('scan-feedback'), pos.server.synced.length];
        ''', online=False)
        self.assertIn('Cambio: $40.00', out[0])
        self.assertEqual(out[1], 1)

    # Cada venta pendiente pertenece a la sucursal donde se cobró

    def second_branch(self):
        return Branch.objects.create(organization=self.org, name='Sucursal 2')

    def test_queued_sale_syncs_in_its_branch_without_the_local_fields(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            pos.run('checkout()');
            await settle();
            const stored = pos.pending()[0];
            await pos.setOnline(true);
            return {stored, sent: pos.server.synced, pending: pos.pending().length};
        ''', online=False)
        self.assertEqual(
            (out['stored']['branch_id'], out['stored']['branch_name']),
            (self.branch.id, 'Matriz'),
        )
        self.assertEqual(out['pending'], 0)
        self.assertEqual(
            sorted(out['sent'][0]),
            ['amount_paid', 'branch_id', 'change', 'charged_total', 'created_at', 'items',
             'offline_id', 'payment_method', 'sale_type'],
        )
        # El servidor comprueba la sucursal; el nombre y el último error son solo de la caja.
        self.assertEqual(out['sent'][0]['branch_id'], self.branch.id)

    def test_sale_of_another_branch_waits_and_is_listed_with_its_name(self):
        other = self.legacy_sale(
            offline_id='offline_2_otra', branch_id=self.branch.id + 1,
            branch_name='Sucursal 2', last_error='Stock insuficiente de Refresco.')
        here = self.legacy_sale(
            offline_id='offline_3_aqui', branch_id=self.branch.id, branch_name='Matriz',
            last_error='Sin respuesta del servidor.')
        out = self.run_page('''
            pos.run('retrySync()');
            await settle();
            return {sent: pos.server.sent('sync-offline'), pending: pos.pending(),
                    panel: pos.text('sync-errors-list'),
                    visible: pos.visible('sync-errors'),
                    badge: pos.text('pending-badge')};
        ''', pendingSales=[other, here])
        self.assertEqual(
            [[sale['offline_id'] for sale in body['sales']] for body in out['sent']],
            [['offline_3_aqui']],
        )
        sent = out['sent'][0]['sales'][0]
        self.assertEqual(sent['branch_id'], self.branch.id)
        self.assertNotIn('branch_name', sent)
        self.assertNotIn('last_error', sent)
        self.assertEqual(out['pending'], [other])
        self.assertTrue(out['visible'])
        for text in ('Sucursal 2', 'cambia a esa sucursal', '$20.00', 'Stock insuficiente'):
            self.assertIn(text, out['panel'])
        self.assertIn('1 venta', out['badge'])

    def test_sale_of_another_branch_is_listed_offline_without_an_error(self):
        other = self.legacy_sale(branch_id=self.branch.id + 1, branch_name='Sucursal 2')
        out = self.run_page('''
            return [pos.visible('sync-errors'), pos.text('sync-errors-list')];
        ''', online=False, pendingSales=[other])
        self.assertTrue(out[0])
        self.assertIn('Sucursal 2', out[1])

    def test_the_active_branch_of_the_server_decides_what_is_sent(self):
        # Otra pestaña cambió de sucursal: esta pantalla todavía muestra Matriz.
        sale = self.legacy_sale(branch_id=self.branch.id, branch_name='Matriz')
        out = self.run_page('''
            return {sent: pos.server.sent('sync-offline').length,
                    pending: pos.pending().length, panel: pos.text('sync-errors-list')};
        ''', pendingSales=[sale], branchId=self.branch.id + 1)
        self.assertEqual((out['sent'], out['pending']), (0, 1))
        for text in ('Recarga la página', 'Matriz'):
            self.assertIn(text, out['panel'])

    def test_nothing_is_sent_without_knowing_the_active_branch(self):
        sale = self.legacy_sale(branch_id=self.branch.id, branch_name='Matriz')
        out = self.run_page('''
            return {sent: pos.server.sent('sync-offline').length,
                    pending: pos.pending().length, panel: pos.text('sync-errors-list')};
        ''', pendingSales=[sale], script={'products-cache': ['network']})
        self.assertEqual((out['sent'], out['pending']), (0, 1))
        self.assertIn('Sin respuesta', out['panel'])

    def test_old_sale_without_branch_needs_a_choice_when_there_are_several(self):
        self.second_branch()
        sale = self.legacy_sale()
        out = self.run_page('''
            pos.run('retrySync()');
            await settle();
            const before = [pos.server.sent('sync-offline').length,
                            pos.text('sync-errors-list')];
            const button = () => pos.el('sync-errors-list').button('Registrar en Matriz');
            pos.window.confirmAnswer = false;
            button().click();
            await settle();
            const refused = pos.server.sent('sync-offline').length;
            pos.window.confirmAnswer = true;
            pos.server.syncErrors = {offline_1_vieja: 'Stock insuficiente de Refresco.'};
            button().click();
            await settle();
            // Un rechazo no la deja atada a esa sucursal.
            const rejected = [pos.pending()[0], pos.text('sync-errors-list')];
            pos.server.syncErrors = {};
            button().click();
            await settle();
            return {before, refused, rejected, sent: pos.server.sent('sync-offline'),
                    pending: pos.pending(), visible: pos.visible('sync-errors')};
        ''', pendingSales=[sale])
        self.assertEqual(out['before'][0], 0)
        self.assertIn('sin sucursal', out['before'][1])
        self.assertEqual(out['refused'], 0)
        self.assertNotIn('branch_id', out['rejected'][0])
        self.assertIn('Stock insuficiente', out['rejected'][1])
        self.assertEqual(out['sent'], [{'sales': [sale]}, {'sales': [sale]}])
        self.assertEqual((out['pending'], out['visible']), ([], False))

    def test_old_sale_is_not_registered_if_the_active_branch_changed(self):
        self.second_branch()
        out = self.run_page('''
            pos.el('sync-errors-list').button('Registrar en Matriz').click();
            await settle();
            return [pos.server.sent('sync-offline').length, pos.pending().length,
                    pos.text('sync-errors-list')];
        ''', pendingSales=[self.legacy_sale()], branchId=self.branch.id + 1)
        self.assertEqual(out[:2], [0, 1])
        self.assertIn('Recarga la página', out[2])

    def test_old_sale_syncs_by_itself_for_a_user_with_one_branch(self):
        self.second_branch()
        self.client.force_login(self.make_user('cajero', 'employee'))
        out = self.run_page('''
            return [pos.server.sent('sync-offline').length, pos.pending().length];
        ''', pendingSales=[self.legacy_sale()])
        self.assertEqual(out, [1, 0])

    # Lo pedido que todavía no se ve en la venta

    NEW_PRODUCT = {
        'id': 800, 'name': 'Nuevo', 'sku': 'N-1', 'barcode': 'NUEVO-1', 'price': 5,
        'wholesale_price': 4.5, 'tax_rate': 0, 'is_taxable': False, 'base_unit': 'pza',
        'allows_decimals': False, 'presentations': [],
    }

    def test_looked_up_code_is_pending_at_once_and_stops_the_payment(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            pos.server.newProducts.push(data.extra);
            const lookup = pos.server.hold('scan-product');
            pos.advance(1000);
            pos.el('barcode-scan').value = 'NUEVO-1';
            pos.enter();
            // Antes de cualquier respuesta ya se ve lo pendiente.
            const atOnce = [pos.visible('pending-changes'), pos.text('pending-changes'),
                            pos.text('scan-feedback')];
            await settle();
            pos.run("setSaleType('wholesale')");
            pos.run('checkout()');
            await settle();
            const looking = [pos.server.sent('checkout').length, pos.text('scan-feedback')];
            const refresh = pos.server.hold('products-cache');
            lookup();
            await settle();
            pos.run('checkout()');
            await settle();
            const refreshing = [pos.server.sent('checkout').length,
                                pos.visible('pending-changes')];
            refresh();
            await settle();
            const after = [pos.server.sent('checkout').length, pos.text('scan-feedback'),
                           pos.visible('pending-changes'), pos.cartText()];
            pos.run('checkout()');
            await settle();
            return {atOnce, looking, refreshing, after,
                    mode: pos.server.sent('add-to-cart')[1].sale_type,
                    sales: pos.server.sales.map(
                        (sale) => sale.lines.map((line) => line.product_name))};
        ''', data={'extra': self.NEW_PRODUCT})
        self.assertTrue(out['atOnce'][0])
        self.assertIn('NUEVO-1', out['atOnce'][1])
        self.assertIn('NUEVO-1', out['atOnce'][2])
        self.assertEqual(out['looking'][0], 0)
        self.assertIn('vuelve a pulsar Cobrar', out['looking'][1])
        self.assertEqual(out['refreshing'], [0, True])
        self.assertEqual((out['after'][0], out['after'][2]), (0, False))
        for text in ('Nuevo agregado', 'vuelve a pulsar Cobrar'):
            self.assertIn(text, out['after'][1])
        self.assertIn('Nuevo', out['after'][3])
        # La línea toma el modo que había al escanear.
        self.assertEqual(out['mode'], 'pos')
        self.assertEqual(out['sales'], [['Refresco', 'Nuevo']])

    def test_scan_during_the_refresh_after_a_sale_is_visible_at_once(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            const release = pos.server.hold('products-cache');
            pos.run('checkout()');
            await settle();
            pos.advance(1000);
            pos.el('barcode-scan').value = 'SODA-1';
            pos.enter();
            const atOnce = [pos.text('scan-feedback'), pos.visible('pending-changes'),
                            pos.text('pending-changes')];
            await settle();
            const waiting = [pos.server.sent('add-to-cart').length, pos.cartText()];
            pos.run('checkout()');
            await settle();
            const blocked = [pos.server.sent('checkout').length, pos.text('scan-feedback')];
            release();
            await settle();
            return {atOnce, waiting, blocked, feedback: pos.text('scan-feedback'),
                    pending: pos.visible('pending-changes'),
                    quantity: pos.server.lines.map((line) => line.quantity)};
        ''')
        self.assertIn('Agregando Refresco', out['atOnce'][0])
        self.assertTrue(out['atOnce'][1])
        self.assertIn('Refresco', out['atOnce'][2])
        self.assertEqual(out['waiting'][0], 1)
        # La línea ya se ve, marcada como sin confirmar.
        self.assertIn('Confirmando', out['waiting'][1])
        self.assertEqual(out['blocked'][0], 1)
        self.assertIn('vuelve a pulsar Cobrar', out['blocked'][1])
        for text in ('Refresco agregado', 'vuelve a pulsar Cobrar'):
            self.assertIn(text, out['feedback'])
        self.assertEqual((out['pending'], out['quantity']), (False, [1]))

    def test_quick_create_is_pending_until_the_product_is_in_the_sale(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            await pos.scan('NUEVO-123');
            pos.el('qc-name').value = 'Queso';
            pos.el('qc-price').value = '2';
            const create = pos.server.hold('quick-create');
            pos.run('quickCreateAndAdd()');
            const atOnce = [pos.visible('pending-changes'), pos.text('pending-changes')];
            await settle();
            pos.run('closeQuickCreate()');
            pos.run('checkout()');
            await settle();
            const creating = [pos.server.sent('checkout').length,
                              pos.text('scan-feedback')];
            const refresh = pos.server.hold('products-cache');
            create();
            await settle();
            pos.run('checkout()');
            await settle();
            const refreshing = pos.server.sent('checkout').length;
            refresh();
            await settle();
            const after = [pos.server.sent('checkout').length, pos.text('scan-feedback'),
                           pos.visible('pending-changes')];
            pos.run('checkout()');
            await settle();
            return {atOnce, creating, refreshing, after,
                    sales: pos.server.sales.map((sale) => sale.lines.length)};
        ''')
        self.assertTrue(out['atOnce'][0])
        self.assertIn('Queso', out['atOnce'][1])
        self.assertEqual(out['creating'][0], 0)
        self.assertIn('vuelve a pulsar Cobrar', out['creating'][1])
        self.assertEqual(out['refreshing'], 0)
        self.assertEqual((out['after'][0], out['after'][2]), (0, False))
        for text in ('Queso agregado', 'vuelve a pulsar Cobrar'):
            self.assertIn(text, out['after'][1])
        self.assertEqual(out['sales'], [2])

    def test_pay_stops_while_a_cart_button_is_unanswered(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            await pos.scan('BOX-24');
            const results = [];
            for (const [route, label] of [['update-item-quantity', '+5'],
                                          ['remove-from-cart', 'Quitar']]) {
                const release = pos.server.hold(route);
                pos.el('cart-items').button(label).click();
                await settle();
                pos.run('checkout()');
                release();
                await settle();
                results.push([pos.server.sent('checkout').length,
                              pos.text('scan-feedback')]);
            }
            pos.run('checkout()');
            await settle();
            return {results, sales: pos.server.sales.map(
                (sale) => sale.lines.map((line) => line.quantity))};
        ''')
        for sent, feedback in out['results']:
            self.assertEqual(sent, 0)
            self.assertEqual(feedback.count('vuelve a pulsar Cobrar'), 1)
        self.assertEqual(out['sales'], [[1]])

    def test_pay_never_charges_a_total_that_was_not_on_screen(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            pos.server.products.find((product) => product.id === data.soda).price = 12;
            const release = pos.server.hold('products-cache');
            pos.run('refreshProductCache()');
            await settle();
            // La copia de la venta, con el precio nuevo, espera detrás del catálogo.
            await pos.setOnline(false);
            const shown = pos.text('cart-total');
            pos.run('checkout()');
            release();
            await settle();
            const first = [pos.pending().length, pos.text('scan-feedback'),
                           pos.text('cart-total')];
            pos.run('checkout()');
            await settle();
            return {shown, first, charged: pos.pending().map((sale) => sale.charged_total)};
        ''')
        self.assertEqual(out['shown'], '$10.00')
        self.assertEqual((out['first'][0], out['first'][2]), (0, '$12.00'))
        self.assertIn('total cambió', out['first'][1])
        self.assertEqual(out['charged'], [12])

    def test_typed_quantity_and_a_cart_button_together_stop_the_payment(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            const release = pos.server.hold('update-item-quantity');
            pos.change(pos.el('cart-items').inputs()[0], '3');
            pos.el('cart-items').button('+5').click();
            pos.run('checkout()');
            release();
            await settle();
            return [pos.server.sent('checkout').length, pos.server.lines[0].quantity];
        ''')
        self.assertEqual(out, [0, 8])

    # Foco y vista

    def test_category_chips_and_camera_return_focus_to_the_scanner(self):
        out = self.run_page('''
            const chip = pos.document.createElement('button');
            const focused = () => pos.document.activeElement.id;
            const results = [];
            chip.focus();
            pos.window.filterProducts(null, chip);
            results.push(focused());
            const start = pos.window.ProcessNovaScanner.start;
            // La cámara puede quedarse con el foco al abrir.
            pos.window.ProcessNovaScanner.start = async (...args) => {
                await null;
                chip.focus();
                return start(...args);
            };
            chip.focus();
            pos.run('toggleCamera()');
            results.push(focused());
            await settle();
            results.push(focused());
            chip.focus();
            pos.run('toggleCamera()');
            await settle();
            results.push(focused());
            pos.window.ProcessNovaScanner.start = async () => {
                chip.focus();
                throw new Error('Sin permiso');
            };
            chip.focus();
            pos.run('toggleCamera()');
            await settle();
            results.push(focused());
            return results;
        ''')
        self.assertEqual(out, ['barcode-scan'] * 5)

    def test_new_or_changed_line_scrolls_into_view(self):
        self.make_product('Chicle', D('1'), '10', barcode='GUM-1')
        out = self.run_page('''
            // Lista de 200 px de alto y líneas de 100 px.
            const list = pos.el('cart-items');
            Object.getPrototypeOf(list).getBoundingClientRect = function () {
                if (this === list) return {top: 0, bottom: 200};
                const top = list.children.indexOf(this) * 100 - list.scrollTop;
                return {top, bottom: top + 100};
            };
            const seen = [];
            for (const code of ['SODA-1', 'BOX-24', 'GUM-1', 'SODA-1']) {
                await pos.scan(code);
                seen.push(list.scrollTop);
            }
            await pos.setOnline(false);
            await pos.scan('GUM-1');
            seen.push(list.scrollTop);
            return seen;
        ''')
        self.assertEqual(out, [0, 0, 100, 0, 100])

    def test_cart_line_buttons_do_not_move_the_page(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            const scanner = pos.el('barcode-scan');
            const options = [];
            for (const label of ['+5', 'Quitar']) {
                pos.el('cart-items').button(label).click();
                options.push([pos.document.activeElement.id, scanner.focusOptions]);
                await settle();
            }
            return options;
        ''')
        self.assertEqual(out, [['barcode-scan', {'preventScroll': True}]] * 2)

    # El servidor guarda la sesión al terminar cada petición: dos a la vez pueden
    # perder la venta en curso, así que la caja las manda una por una.

    def test_catalog_refresh_after_payment_does_not_overlap_the_next_sale(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            const release = pos.server.hold('products-cache');
            pos.run('checkout()');
            await settle();
            await pos.scan('SODA-1');
            const early = pos.server.sent('add-to-cart').length;
            release();
            await settle();
            return {early, late: pos.server.sent('add-to-cart').length,
                    overlaps: pos.server.overlaps};
        ''')
        self.assertEqual(out, {'early': 1, 'late': 2, 'overlaps': []})

    def test_sync_and_code_lookup_do_not_overlap_cart_changes(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            pos.run('checkout()');
            const release = pos.server.hold('sync-offline');
            await pos.setOnline(true);
            await pos.scan('SODA-1');
            const early = pos.server.sent('add-to-cart').length;
            release();
            await settle();
            const free = pos.server.hold('add-to-cart');
            await pos.scan('BOX-24');
            await pos.scan('DESCONOCIDO');
            const looked = pos.server.sent('scan-product').length;
            free();
            await settle();
            pos.el('qc-name').value = 'Nuevo';
            pos.el('qc-price').value = '1';
            pos.run('quickCreateAndAdd()');
            pos.run('retrySync()');
            await settle();
            return {early, looked, adds: pos.server.sent('add-to-cart').length,
                    overlaps: pos.server.overlaps};
        ''', online=False)
        self.assertEqual(out, {'early': 0, 'looked': 0, 'adds': 3, 'overlaps': []})

    # Alta rápida

    def test_quick_create_sends_the_unit_and_omits_a_long_sku(self):
        out = self.run_page('''
            const code = '7'.repeat(120);
            await pos.scan(code);
            const opened = pos.visible('quick-create-modal');
            pos.el('qc-name').value = 'Queso';
            pos.el('qc-price').value = '200';
            pos.el('qc-unit').value = 'kg';
            pos.el('qc-quantity').value = '2,5';
            pos.run('quickCreateAndAdd(); quickCreateAndAdd();');
            await settle();
            return {opened, sent: pos.server.sent('quick-create'),
                    quick: pos.visible('quick-create-modal'),
                    window: pos.visible('line-modal'), title: pos.text('line-title')};
        ''')
        self.assertTrue(out['opened'])
        self.assertEqual(out['sent'], [{
            'barcode': '7' * 120, 'name': 'Queso', 'price': '200', 'quantity': '2,5',
            'base_unit': 'kg',
        }])
        self.assertEqual(
            (out['quick'], out['window'], out['title']), (False, True, 'Queso'),
        )

    def test_quick_create_shows_the_server_error(self):
        message = 'Este código de barras ya lo usa otro producto o presentación.'
        out = self.run_page('''
            await pos.scan('REPETIDO');
            pos.el('qc-name').value = 'Otro';
            pos.el('qc-price').value = '1';
            pos.server.fail('quick-create', {status: 400, body: {error: data.message}});
            pos.run('quickCreateAndAdd()');
            await settle();
            const shown = [pos.text('qc-error'), pos.visible('quick-create-modal')];
            pos.run('quickCreateAndAdd()');
            await settle();
            return {shown, sent: pos.server.sent('quick-create'),
                    added: pos.server.sent('add-to-cart').length};
        ''', data={'message': message})
        self.assertEqual(out['shown'], [message, True])
        self.assertEqual(out['sent'][0]['sku'], 'REPETIDO')
        self.assertEqual(out['sent'][0]['base_unit'], 'pza')
        self.assertEqual(out['added'], 1)

    # Sucursal

    def test_branch_switch(self):
        out = self.run_page('''
            await pos.scan('SODA-1');
            await pos.setOnline(false);
            await pos.setOnline(true);
            pos.run("switchBranch('3')");
            await settle();
            const blocked = [pos.server.sent('switch-branch').length,
                             pos.text('scan-feedback')];
            pos.run('clearCart()');
            await settle();
            pos.run("switchBranch('3')");
            await settle();
            return {blocked, sent: pos.server.sent('switch-branch'),
                    reloads: pos.window.location.reloads};
        ''')
        self.assertEqual(out['blocked'][0], 0)
        self.assertIn('venta', out['blocked'][1])
        self.assertEqual((out['sent'], out['reloads']), ([{'branch_id': 3}], 1))


@needs_node
@needs_node
class PosKeypadTests(PageTestCase):
    """La caja con el teclado a la vista, el cobro y las pantallas angostas."""

    run_page = PosScreenTests.run_page

    def fresh(self, body, **options):
        return self.run_page(body, storage={}, **options)

    def test_a_weighed_product_opens_on_amount_and_the_keys_sell_25_pesos(self):
        out = self.fresh('''
            await pos.scan('JAM-1');
            const label = pos.text('line-input-label');
            const idle = pos.visible('keypad-idle');
            pos.run("keypadPress('2')");
            pos.run("keypadPress('5')");
            const preview = pos.text('line-preview');
            pos.submit();
            await settle();
            return {label, idle, preview, cart: pos.cartText(), after: pos.visible('keypad-idle')};
        ''')
        self.assertEqual(out['label'], 'Monto ($)')
        self.assertFalse(out['idle'])
        self.assertIn('0.139 kg', out['preview'])
        self.assertIn('0.139 kg', out['cart'])
        self.assertTrue(out['after'])

    def test_a_shortcut_writes_its_value(self):
        out = self.fresh('''
            await pos.scan('JAM-1');
            const offered = pos.text('line-shortcuts');
            pos.run("useShortcut('20')");
            return [offered, pos.el('line-input').value, pos.text('line-total')];
        ''')
        self.assertIn('$10', out[0])
        self.assertEqual(out[1:], ['20', 'Se cobra: $20.00'])

    def test_the_chosen_mode_is_remembered(self):
        out = self.fresh('''
            await pos.scan('JAM-1');
            pos.run("setLineTab('measure')");
            pos.run('closeLineWindow()');
            await pos.scan('JAM-1');
            return [pos.text('line-input-label'), pos.storage.getItem('pos-line-tab')];
        ''')
        self.assertTrue(out[0].startswith('Cantidad en'), out[0])
        self.assertEqual(out[1], 'measure')

    def test_blocked_storage_still_opens_on_amount(self):
        out = self.fresh('''
            const read = pos.storage.getItem, write = pos.storage.setItem;
            const blocked = () => { throw new Error('bloqueado'); };
            pos.storage.getItem = (key) => (key === 'pos-line-tab' ? blocked() : read(key));
            pos.storage.setItem = (key, value) => (key === 'pos-line-tab' ? blocked() : write(key, value));
            await pos.scan('JAM-1');
            const first = pos.text('line-input-label');
            pos.run("setLineTab('measure')");
            return [first, pos.text('line-input-label')];
        ''')
        self.assertEqual(out[0], 'Monto ($)')
        self.assertTrue(out[1].startswith('Cantidad en'), out[1])

    def test_the_first_key_replaces_a_prefilled_quantity(self):
        out = self.fresh(f'''
            pos.run('openPresentations({self.soda.id})');
            const seen = [pos.el('line-input').value];
            for (const key of ['3', '2', '.']) {{
                pos.run(`keypadPress('${{key}}')`);
                seen.push(pos.el('line-input').value);
            }}
            return seen;
        ''')
        self.assertEqual(out, ['1', '3', '32', '32'])

    def test_keys_without_a_capture_set_the_next_quantity(self):
        out = self.fresh('''
            pos.run("keypadPress('3')");
            await pos.scan('soda-1');
            return pos.server.sent('add-to-cart').map((body) => body.quantity);
        ''')
        self.assertEqual([str(value) for value in out], ['3'])

    def test_a_typed_quantity_applies_to_the_next_product_only(self):
        out = self.fresh('''
            pos.run("keypadPress('3')");
            await pos.scan('soda-1');
            await pos.scan('soda-1');
            return pos.server.sent('add-to-cart').map((body) => body.quantity);
        ''')
        self.assertEqual([str(value) for value in out], ['3', '1'])

    def test_a_fraction_typed_for_pieces_adds_nothing_and_says_so(self):
        out = self.fresh('''
            pos.el('scan-quantity').value = '0.5';
            await pos.scan('soda-1');
            return [pos.server.sent('add-to-cart').length, pos.text('scan-feedback')];
        ''')
        self.assertEqual(out[0], 0)
        self.assertIn('entero', out[1])

    def test_keys_capture_the_cash_received(self):
        out = self.fresh('''
            await pos.scan('soda-1');
            pos.run("setKeypadTarget('paid')");
            pos.run("keypadPress('5')");
            pos.run("keypadPress('0')");
            return [pos.el('amount-paid').value, pos.visible('change-display')];
        ''')
        self.assertEqual(out, ['50', True])

    def test_adding_a_product_takes_the_keys_back_from_the_cash(self):
        out = self.fresh('''
            await pos.scan('soda-1');
            pos.run("setKeypadTarget('paid')");
            pos.run("keypadPress('5')");
            await pos.scan('soda-1');
            pos.run("keypadPress('3')");
            return [pos.el('amount-paid').value, pos.el('scan-quantity').value];
        ''')
        self.assertEqual([str(value) for value in out], ['5', '3'])

    def test_a_line_shows_at_once_while_the_server_answers(self):
        out = self.fresh('''
            const release = pos.server.hold('add-to-cart');
            await pos.scan('soda-1');
            const waiting = [pos.cartText(), pos.text('cart-total')];
            await pos.run('checkout()');
            await settle();
            const held = pos.server.sent('checkout').length;
            release();
            await settle();
            return {waiting, held, cart: pos.cartText(), total: pos.text('cart-total')};
        ''')
        self.assertIn('Confirmando', out['waiting'][0])
        self.assertIn(self.soda.name, out['waiting'][0])
        self.assertEqual(out['waiting'][1], out['total'])
        self.assertNotEqual(out['total'], '$0.00')
        self.assertEqual(out['held'], 0)
        self.assertNotIn('Confirmando', out['cart'])

    def test_a_rejected_line_disappears_and_says_why(self):
        out = self.fresh('''
            const release = pos.server.hold('add-to-cart');
            pos.server.fail('add-to-cart',
                {status: 400, body: {error: 'Stock insuficiente. Disponible: 0'}});
            await pos.scan('soda-1');
            const waiting = pos.cartText();
            release();
            await settle();
            return {waiting, cart: pos.cartText(), total: pos.text('cart-total'),
                    feedback: pos.text('scan-feedback')};
        ''')
        self.assertIn('Confirmando', out['waiting'])
        self.assertIn('La venta está vacía', out['cart'])
        self.assertEqual(out['total'], '$0.00')
        self.assertIn('Stock insuficiente', out['feedback'])

    def test_a_removed_line_leaves_at_once_and_returns_if_refused(self):
        out = self.fresh('''
            await pos.scan('soda-1');
            const full = pos.text('cart-total');
            const release = pos.server.hold('remove-from-cart');
            pos.server.fail('remove-from-cart', {status: 400, body: {error: 'No se pudo quitar.'}});
            pos.run('removeLine(serverCart.items[0].key)');
            await settle();
            const waiting = [pos.cartText(), pos.text('cart-total')];
            release();
            await settle();
            return {full, waiting, after: pos.text('cart-total')};
        ''')
        self.assertIn('La venta está vacía', out['waiting'][0])
        self.assertEqual(out['waiting'][1], '$0.00')
        self.assertEqual(out['after'], out['full'])

    def test_cash_typed_with_a_thousands_comma_is_read_whole(self):
        out = self.fresh('''
            await pos.scan('soda-1');
            pos.type('amount-paid', '1,000');
            await pos.run('checkout()');
            await settle();
            return pos.server.sent('checkout')[0].amount_paid;
        ''')
        self.assertEqual(out, 1000)

    def test_a_key_after_a_quick_amount_starts_over(self):
        out = self.fresh('''
            await pos.scan('soda-1');
            pos.run("setKeypadTarget('paid')");
            pos.run("keypadPress('2')");
            pos.run('addPaidAmount(100)');
            pos.run("keypadPress('5')");
            return pos.el('amount-paid').value;
        ''')
        self.assertEqual(out, '5')

    def test_adding_a_piece_during_a_capture_keeps_what_was_typed(self):
        out = self.fresh(f'''
            await pos.scan('JAM-1');
            pos.run("keypadPress('2')");
            pos.run('addProduct({self.soda.id})');
            await settle();
            pos.run("keypadPress('5')");
            return pos.el('line-input').value;
        ''')
        self.assertEqual(out, '25')

    def test_charging_waits_for_an_unfinished_capture(self):
        out = self.fresh('''
            await pos.scan('soda-1');
            await pos.scan('JAM-1');
            pos.run("keypadPress('5')");
            await pos.run('checkout()');
            await settle();
            return [pos.server.sent('checkout').length, pos.text('scan-feedback')];
        ''')
        self.assertEqual(out[0], 0)
        self.assertIn('Agrega o cancela', out[1])

    def test_the_pay_button_says_what_it_charges(self):
        out = self.fresh('''
            const empty = [pos.text('checkout-btn'), pos.text('checkout-reason')];
            await pos.scan('soda-1');
            const full = [pos.text('checkout-btn'), pos.text('cart-total'), pos.text('checkout-reason')];
            await pos.run('checkout()');
            await settle();
            return {empty, full, after: pos.text('checkout-btn')};
        ''')
        self.assertEqual(out['empty'], ['Cobrar', 'Agrega un producto para cobrar.'])
        self.assertEqual(out['full'][0], f"Cobrar {out['full'][1]}")
        self.assertEqual(out['full'][2], '')
        self.assertEqual(out['after'], 'Cobrar')

    def test_the_payment_method_is_chosen_with_buttons(self):
        out = self.fresh('''
            await pos.scan('soda-1');
            pos.run("setPaymentMethod('transfer')");
            const active = pos.el('pay-transfer').className;
            await pos.run('checkout()');
            await settle();
            return [active, pos.server.sent('checkout')[0].payment_method];
        ''')
        self.assertIn('bg-brand-600', out[0])
        self.assertEqual(out[1], 'transfer')

    def test_small_screens_show_one_zone_at_a_time(self):
        out = self.fresh('''
            const zones = () => ['zone-list', 'zone-keypad'].map(
                (id) => !pos.el(id).classList.contains('max-[1100px]:hidden'));
            const start = zones();
            await pos.scan('JAM-1');
            const capturing = zones();
            const tabsWhileCapturing = pos.visible('zone-tabs');
            const scanBarHidden = () => pos.el('scan-bar').classList.contains('max-[720px]:hidden');
            const barWhileCapturing = scanBarHidden();
            pos.run('closeLineWindow()');
            const tabsAfter = pos.visible('zone-tabs');
            const barAfter = scanBarHidden();
            await pos.scan('soda-1');
            const sheet = () => !pos.el('cart-panel').classList.contains('max-[720px]:invisible');
            const closed = sheet();
            pos.run('toggleTicket()');
            const opened = [pos.el('cart-panel').classList.contains('ticket-open'),
                            pos.text('ticket-bar-label')];
            return {start, opened, capturing, tabsWhileCapturing, tabsAfter, back: zones(),
                    barWhileCapturing, barAfter,
                    closed, open: sheet(),
                    bar: pos.text('ticket-bar-total'), total: pos.text('cart-total')};
        ''')
        self.assertEqual(out['start'], [True, False])
        self.assertEqual(out['capturing'], [False, True])
        # Sin pestañas mientras se captura: el teclado completo cabe en una tableta.
        self.assertEqual((out['tabsWhileCapturing'], out['tabsAfter']), (False, True))
        # En el teléfono el buscador cede su sitio al teclado mientras se captura.
        self.assertEqual((out['barWhileCapturing'], out['barAfter']), (True, False))
        self.assertEqual(out['back'], [True, False])
        self.assertEqual((out['closed'], out['open']), (False, True))
        # Abierta, el aviso va dentro del ticket y la barra dice cómo cerrarla.
        self.assertEqual(out['opened'], [True, 'Volver a productos'])
        self.assertEqual(out['bar'], out['total'])


@needs_node
class PosUpdateNodeTests(SimpleTestCase):
    def test_node_suite_passes(self):
        result = subprocess.run(
            ['node', '--test', 'tests/js/pos_update.test.js'],
            cwd=settings.BASE_DIR, capture_output=True, text=True, encoding='utf-8', timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class ServiceWorkerTests(SimpleTestCase):
    CACHE = 'processnova-pos-v12'
    LOCAL = (
        '/sales/pos/', '/static/js/barcode-scanner.js',
        '/static/vendor/barcode-detector/ponyfill.js', '/static/vendor/barcode-detector/zxing_reader.wasm',
        '/static/js/pos-math.js', '/static/js/pos-cart.js', '/static/js/pos-offline.js',
        '/static/js/pn-ui.js', '/static/js/pos-keypad.js',
        '/static/js/pn-app.js', '/static/js/pn-update.js',
    )

    def run_worker(self, body, routes=None):
        served = {ORIGIN + path: {'body': path} for path in self.LOCAL}
        served.update(routes or {})
        setup = (
            'const sw = harness.createServiceWorker('
            'require("fs").readFileSync(process.argv[2], "utf8"), input.routes);'
        )
        return node(
            async_script(setup, body), {'routes': served, 'data': None}, HARNESS, SW_PATH,
        )

    def test_precache_holds_the_register_and_its_scanner(self):
        out = self.run_worker('''
            await sw.install();
            return Object.fromEntries([...sw.stores].map(
                ([name, rows]) => [name, [...rows.keys()].sort()]));
        ''')
        self.assertEqual(out[self.CACHE], sorted(ORIGIN + path for path in self.LOCAL))

    def test_worker_no_longer_depends_on_the_tailwind_cdn(self):
        # El CSS sale compilado de /static/: precachear el CDN era peso muerto y un punto de falla.
        source = SW_PATH.read_text(encoding='utf-8')
        self.assertNotIn('cdn.tailwindcss.com', source)

    def test_precache_holds_every_static_file_the_register_names(self):
        # En producción la hoja de estilos lleva un hash en el nombre: se lee de la propia página.
        served = {url: {'body': 'x'} for url in (ORIGIN + path for path in self.LOCAL)}
        served[ORIGIN + '/sales/pos/'] = {'body': (
            '<link rel="stylesheet" href="/static/css/tailwind.abc123.css">'
            '<img src="/static/img/nova-oscuro.def456.webp">'
            '<a href="/inventory/">x</a>'
        )}
        named = ['/static/css/tailwind.abc123.css', '/static/img/nova-oscuro.def456.webp']
        served.update({ORIGIN + path: {'body': 'x'} for path in named})

        out = self.run_worker('''
            await sw.install();
            return [...sw.stores.values()].flatMap((rows) => [...rows.keys()]);
        ''', routes=served)

        for path in named:
            self.assertIn(ORIGIN + path, out)
        self.assertNotIn(ORIGIN + '/inventory/', out)

    def test_old_cache_is_removed(self):
        out = self.run_worker('''
            await sw.caches.open('processnova-pos-v1');
            await sw.caches.open('processnova-pos-v2');
            await sw.install();
            await sw.activate();
            return sw.caches.keys();
        ''')
        self.assertEqual(out, [self.CACHE])

    def test_offline_page_only_answers_navigation(self):
        out = self.run_worker('''
            await sw.install();
            sw.state.online = false;
            const get = (path, mode) => sw.request(path, {mode});
            return {
                page: await get('/sales/pos/', 'navigate'),
                other: await get('/inventory/', 'navigate'),
                query: await get('/sales/pos/?x=1', 'navigate'),
                script: await get('/static/js/pos-cart.js', 'no-cors'),
                missing: await get('/static/js/no-guardado.js', 'no-cors'),
                api: await get('/sales/api/get-cart/', 'cors'),
                shell: await get('/static/js/pn-ui.js', 'no-cors'),
            };
        ''')
        for key in ('page', 'other', 'query'):
            self.assertEqual(out[key]['body'], '/sales/pos/', key)
        self.assertEqual(out['script']['body'], '/static/js/pos-cart.js')
        self.assertEqual(out['shell']['body'], '/static/js/pn-ui.js')
        for key in ('missing', 'api'):
            self.assertEqual(out[key]['type'], 'error', key)

    def test_what_is_stored_while_online(self):
        routes = {
            ORIGIN + '/static/css/tailwind.abc.css': {'body': 'css'},
            ORIGIN + '/sales/api/get-cart/': {'body': 'cart'},
            ORIGIN + '/sales/pos/': {'body': 'login', 'redirected': True},
        }
        out = self.run_worker('''
            await sw.install();
            await sw.request('/static/css/tailwind.abc.css', {mode: 'no-cors'});
            await sw.request('/sales/api/get-cart/', {mode: 'cors'});
            await sw.request('/sales/pos/', {mode: 'navigate'});
            return {
                stored: [...sw.stores.get('processnova-pos-v12').keys()],
                fonts: await sw.request('https://fonts.googleapis.com/css2', {}),
                post: await sw.request('/sales/api/checkout/', {method: 'POST'}),
            };
        ''', routes)
        self.assertIn(ORIGIN + '/static/css/tailwind.abc.css', out['stored'])
        self.assertNotIn(ORIGIN + '/sales/api/get-cart/', out['stored'])
        # La página de entrada nunca ocupa el lugar de la caja.
        self.assertNotIn(ORIGIN + '/sales/pos/', out['stored'])
        self.assertEqual((out['fonts'], out['post']), ('sin interceptar', 'sin interceptar'))
