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

D = Decimal
JS_DIR = settings.BASE_DIR / 'static' / 'js'
HARNESS = settings.BASE_DIR / 'tests' / 'js' / 'pos_harness.js'
SW_PATH = settings.BASE_DIR / 'static' / 'sw.js'
ORIGIN = 'http://caja.test'
needs_node = skipUnless(shutil.which('node'), 'node no está instalado')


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
        if tag == 'script':
            self._script = [attrs.get('src'), '']
        if tag == 'option' and self._select is not None:
            if self._select['value'] is None or 'selected' in attrs:
                self._select['value'] = attrs.get('value', '')
        if 'id' in attrs:
            element = {'id': attrs['id'], 'tag': tag, 'class': attrs.get('class', ''),
                       'value': attrs.get('value', '')}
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
        for path in (JS_DIR / 'pos-cart.js', JS_DIR / 'pos-offline.js', SW_PATH):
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

    def test_cards_show_unit_measure_button_and_presentations(self):
        html = self.page()
        self.assertIn('/ kg', html)
        self.assertEqual(html.count('Peso / $ Monto'), 1)
        self.assertIn(f'openPresentations({self.soda.id})', html)
        self.assertNotIn(f'openPresentations({self.ham.id})', html)
        # Una pieza conserva sus botones rápidos; un producto por peso no suma 5 kg.
        self.assertIn(f'addProduct({self.soda.id}, 5)', html)
        self.assertNotIn(f'addProduct({self.ham.id}, 5)', html)

    def test_inactive_presentation_has_no_button(self):
        self.box.is_active = False
        self.box.save()
        self.assertNotIn('onclick="openPresentations(', self.page())

    def test_pay_button_ignores_the_second_click_of_a_double_click(self):
        self.assertIn('onclick="if (event.detail < 2) checkout()"', self.page())

    def test_product_text_is_escaped(self):
        self.make_product('</script><img src=x onerror=alert(1)>', D('1'), '1')
        self.assertNotIn('<img src=x', self.page())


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

    def test_checkout_is_sent_once_and_prints_the_receipt(self):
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
                    receipts: pos.printed.map((win) => win.html),
                    printed: pos.printed.map((win) => win.printed),
                    paid: pos.el('amount-paid').value,
                    button: pos.text('checkout-btn'),
                    focus: pos.document.activeElement.id};
        ''')
        self.assertEqual(out['sent'], [{
            'payment_method': 'cash', 'amount_paid': 50, 'sale_type': 'pos',
            'customer_id': '',
        }])
        self.assertTrue(out['busy'])
        self.assertEqual(out['printed'], [True])
        receipt = out['receipts'][0]
        for text in ('V-1', 'Refresco', '2 pza x $10.00', '$20.00', '$50.00', '$30.00'):
            self.assertIn(text, receipt)
        self.assertIn('vacía', out['cart'])
        self.assertEqual((out['paid'], out['focus']), ('0', 'barcode-scan'))

    def test_product_text_is_never_read_as_html(self):
        name = '<img src=x onerror=alert(1)>"\''
        self.make_product(name, D('5'), '5', barcode='XSS-1')
        out = self.run_page('''
            await pos.scan('XSS-1');
            const cart = pos.cartText();
            const feedback = pos.text('scan-feedback');
            pos.run('checkout()');
            await settle();
            return {cart, feedback, html: pos.document.htmlWrites,
                    receipt: pos.printed[0].html};
        ''')
        self.assertIn(name, out['cart'])
        self.assertIn(name, out['feedback'])
        self.assertFalse([html for html in out['html'] if '<img' in html])
        self.assertNotIn('<img', out['receipt'])
        self.assertIn('&lt;img', out['receipt'])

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
                    receipt: pos.printed[0].html};
        ''')
        self.assertEqual((out['early'], out['quantity']), (0, 3))
        self.assertIn('3 pza', out['receipt'])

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
        self.assertIn('vuelve a pulsar Pagar', out['rejected'][1])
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
        self.assertIn('vuelve a pulsar Pagar', out['blocked'][1])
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
            {'product_id': self.soda.id, 'quantity': 1},
            {'product_id': self.soda.id, 'presentation_id': self.box.id, 'quantity': 1},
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
                {'product_id': self.soda.id, 'quantity': 2},
                {'product_id': self.soda.id, 'presentation_id': self.box.id, 'quantity': 1},
                {'product_id': self.ham.id, 'quantity': 0.139, 'amount': 25},
            ],
            'payment_method': 'card_debit', 'amount_paid': 500, 'change': 215,
            'sale_type': 'pos', 'charged_total': 285,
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

    def test_wholesale_offline_reprices_but_keeps_amount_lines(self):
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
            const total = pos.text('cart-total');
            const cart = pos.cartText();
            pos.run('checkout()');
            await settle();
            return {total, cart, sale: pos.pending()[0]};
        ''', online=False)
        self.assertEqual(out['total'], '$43.00')
        self.assertIn('$9.00', out['cart'])
        self.assertEqual(
            (out['sale']['sale_type'], out['sale']['charged_total']), ('wholesale', 43),
        )
        self.assertEqual(out['sale']['items'][1]['amount'], 25)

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
            [[{'product_id': self.soda.id, 'quantity': 2}]],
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
        self.assertEqual(out['synced'], [[{'product_id': self.soda.id, 'quantity': 2}]])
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
class ServiceWorkerTests(SimpleTestCase):
    CACHE = 'processnova-pos-v2'
    LOCAL = (
        '/sales/pos/', '/static/js/barcode-scanner.js', '/static/js/html5-qrcode.min.js',
        '/static/js/pos-math.js', '/static/js/pos-cart.js', '/static/js/pos-offline.js',
    )
    TAILWIND = 'https://cdn.tailwindcss.com/'
    JSDELIVR = 'https://cdn.jsdelivr.net/npm/html5-qrcode@2.3.8/html5-qrcode.min.js'

    def run_worker(self, body, routes=None):
        served = {ORIGIN + path: {'body': path} for path in self.LOCAL}
        served[self.TAILWIND] = {'body': 'tailwind', 'type': 'opaque'}
        served[self.JSDELIVR] = 'fail'
        served.update(routes or {})
        setup = (
            'const sw = harness.createServiceWorker('
            'require("fs").readFileSync(process.argv[2], "utf8"), input.routes);'
        )
        return node(
            async_script(setup, body), {'routes': served, 'data': None}, HARNESS, SW_PATH,
        )

    def test_precache_survives_a_third_party_failure(self):
        out = self.run_worker('''
            await sw.install();
            return Object.fromEntries([...sw.stores].map(
                ([name, rows]) => [name, [...rows.keys()].sort()]));
        ''')
        self.assertEqual(
            out[self.CACHE], sorted([ORIGIN + path for path in self.LOCAL] + [self.TAILWIND]),
        )

    def test_old_cache_is_removed(self):
        out = self.run_worker('''
            await sw.caches.open('processnova-pos-v1');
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
                tailwind: await get('https://cdn.tailwindcss.com/', 'no-cors'),
            };
        ''')
        for key in ('page', 'other', 'query'):
            self.assertEqual(out[key]['body'], '/sales/pos/', key)
        self.assertEqual(out['script']['body'], '/static/js/pos-cart.js')
        self.assertEqual(out['tailwind']['body'], 'tailwind')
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
                stored: [...sw.stores.get('processnova-pos-v2').keys()],
                fonts: await sw.request('https://fonts.googleapis.com/css2', {}),
                post: await sw.request('/sales/api/checkout/', {method: 'POST'}),
            };
        ''', routes)
        self.assertIn(ORIGIN + '/static/css/tailwind.abc.css', out['stored'])
        self.assertNotIn(ORIGIN + '/sales/api/get-cart/', out['stored'])
        # La página de entrada nunca ocupa el lugar de la caja.
        self.assertNotIn(ORIGIN + '/sales/pos/', out['stored'])
        self.assertEqual((out['fonts'], out['post']), ('sin interceptar', 'sin interceptar'))
