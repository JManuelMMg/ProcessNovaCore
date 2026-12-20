"""Carrito de la caja en JavaScript (static/js/pos-cart.js), ejecutado con node."""
import json
import random
import shutil
import subprocess
from decimal import Decimal as D
from unittest import skipUnless

from django.conf import settings
from django.test import SimpleTestCase
from django.urls import reverse

from apps.inventory.units import QuantityError, parse_quantity
from apps.sales.models import Sale
from apps.sales.test_cart import CartTestCase

JS_DIR = settings.BASE_DIR / 'static' / 'js'
SCRIPTS = [JS_DIR / 'pos-math.js', JS_DIR / 'pos-cart.js']

PIECE = {
    'id': 1, 'name': 'Refresco', 'sku': 'REF-1', 'barcode': 'SODA-1', 'price': 116,
    'wholesale_price': 104.4, 'tax_rate': 16, 'is_taxable': True, 'base_unit': 'pza',
    'allows_decimals': False,
    'presentations': [
        {'id': 7, 'name': 'Caja 24', 'factor': 24, 'barcode': 'BOX-24', 'price': 2500,
         'wholesale_price': 2500},
        {'id': 8, 'name': 'Medio paquete', 'factor': 0.5, 'barcode': '', 'price': 60,
         'wholesale_price': 54},
    ],
}
HAM = {
    'id': 2, 'name': 'Jamón', 'sku': 'JAM-9', 'barcode': 'JAM-1', 'price': 180,
    'wholesale_price': 162, 'tax_rate': 16, 'is_taxable': True, 'base_unit': 'kg',
    'allows_decimals': True,
    'presentations': [
        {'id': 9, 'name': 'Pieza entera', 'factor': 3, 'barcode': 'REF-1', 'price': 500,
         'wholesale_price': 500},
    ],
}


def run_node(body, data=None):
    """Ejecuta `body` (JavaScript con return) y devuelve lo que regrese.

    Dentro hay `data` y `attempt(f)`, que devuelve el error de la caja como texto.
    """
    script = (
        'process.argv.slice(1).forEach((path) => require(path));'
        'const data = JSON.parse(require("fs").readFileSync(0, "utf8"));'
        'const attempt = (f) => { try { return {value: f()}; } catch (error) {'
        ' if (!(error instanceof PosCart.CartError)) throw error;'
        ' return {error: error.message}; } };'
        f'console.log(JSON.stringify((() => {{ {body} }})()));'
    )
    result = subprocess.run(
        ['node', '-e', script, *map(str, SCRIPTS)],
        input=json.dumps(data), capture_output=True, text=True, encoding='utf-8', timeout=60,
    )
    if result.returncode != 0:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout)


@skipUnless(shutil.which('node'), 'node no está instalado')
class PosCartTests(SimpleTestCase):
    def run_cart(self, body, **data):
        return run_node(body, {'piece': PIECE, 'ham': HAM, **data})

    def test_same_piece_twice_is_quantity_two_and_input_is_not_modified(self):
        out = self.run_cart('''
            const empty = [];
            const first = PosCart.addLine(empty, data.piece);
            const copy = JSON.stringify(first);
            const second = PosCart.addLine(first, data.piece, {quantity: 1});
            return {empty, unchanged: JSON.stringify(first) === copy,
                    sameArray: first === second, second};
        ''')
        self.assertEqual(out['empty'], [])
        self.assertTrue(out['unchanged'])
        self.assertFalse(out['sameArray'])
        self.assertEqual(len(out['second']), 1)
        line = out['second'][0]
        self.assertEqual(
            (line['quantity'], line['unit_price'], line['total']), (2, 116, 232),
        )

    def test_line_has_the_server_fields(self):
        line = self.run_cart('return PosCart.addLine([], data.piece)[0];')
        self.assertEqual(
            (line['product_id'], line['presentation_id'], line['product_name'],
             line['unit_label'], line['allows_decimals'], line['requested_amount']),
            (1, None, 'Refresco', 'pza', False, None),
        )
        self.assertEqual((line['subtotal'], line['tax_amount'], line['total']), (100, 16, 116))
        self.assertTrue(line['key'])

    def test_keys_are_unique(self):
        keys = self.run_cart('''
            let lines = PosCart.addLine([], data.ham, {amount: '25'});
            lines = PosCart.addLine(lines, data.ham, {amount: '25'});
            lines = PosCart.addLine(lines, data.piece);
            return lines.map((line) => line.key);
        ''')
        self.assertEqual(len(set(keys)), 3)

    def test_totals_of_a_taxed_product(self):
        totals = self.run_cart('return PosCart.totals(PosCart.addLine([], data.piece));')
        self.assertEqual(totals, {'subtotal': 100, 'tax': 16, 'total': 116})

    def test_totals_do_not_accumulate_float_error(self):
        totals = self.run_cart('''
            return PosCart.totals([
                {subtotal: 0.1, tax_amount: 0, total: 0.1},
                {subtotal: 0.2, tax_amount: 0, total: 0.2},
            ]);
        ''')
        self.assertEqual(totals, {'subtotal': 0.3, 'tax': 0, 'total': 0.3})
        self.assertEqual(self.run_cart('return PosCart.totals([]);'),
                         {'subtotal': 0, 'tax': 0, 'total': 0})

    def test_exempt_product_has_no_tax(self):
        line = self.run_cart('''
            return PosCart.addLine([], {...data.piece, is_taxable: false})[0];
        ''')
        self.assertEqual((line['subtotal'], line['tax_amount'], line['tax_rate']), (116, 0, 0))

    def test_sale_by_amount_charges_exactly_the_amount(self):
        line = self.run_cart("return PosCart.addLine([], data.ham, {amount: '25'})[0];")
        self.assertEqual(
            (line['quantity'], line['total'], line['subtotal'], line['tax_amount'],
             line['requested_amount'], line['unit_label'], line['allows_decimals']),
            (0.139, 25, 21.55, 3.45, 25, 'kg', True),
        )

    def test_amount_with_comma(self):
        line = self.run_cart("return PosCart.addLine([], data.ham, {amount: ' 25,50 '})[0];")
        self.assertEqual((line['total'], line['requested_amount']), (25.5, 25.5))

    def test_amount_lines_are_kept_separate(self):
        lines = self.run_cart('''
            let lines = PosCart.addLine([], data.ham, {amount: 25});
            lines = PosCart.addLine(lines, data.ham, {amount: 25});
            lines = PosCart.addLine(lines, data.ham, {quantity: 0.5});
            return PosCart.addLine(lines, data.ham, {quantity: '0,25'});
        ''')
        self.assertEqual(
            [(line['quantity'], line['requested_amount'], line['total']) for line in lines],
            [(0.139, 25, 25), (0.139, 25, 25), (0.75, None, 135)],
        )

    def test_decimal_quantities_add_without_float_error(self):
        lines = self.run_cart('''
            const lines = PosCart.addLine([], data.ham, {quantity: 0.1});
            return PosCart.addLine(lines, data.ham, {quantity: 0.2});
        ''')
        self.assertEqual(lines[0]['quantity'], 0.3)

    def test_presentation_uses_its_price_and_its_own_line(self):
        out = self.run_cart('''
            let lines = PosCart.addLine([], data.piece);
            lines = PosCart.addLine(lines, data.piece, {presentationId: 7});
            lines = PosCart.addLine(lines, data.piece,
                {presentationId: '7', quantity: 2, saleType: 'wholesale'});
            return lines;
        ''')
        self.assertEqual(len(out), 2)
        box = out[1]
        self.assertEqual(
            (box['presentation_id'], box['unit_label'], box['quantity'], box['unit_price'],
             box['total'], box['allows_decimals']),
            (7, 'Caja 24', 3, 2500, 7500, False),
        )

    def test_wholesale_and_merged_line_takes_the_current_price(self):
        out = self.run_cart('''
            let lines = PosCart.addLine([], data.ham, {amount: 25});
            lines = PosCart.addLine(lines, data.ham, {quantity: 1});
            return PosCart.addLine(lines, data.ham, {quantity: 1, saleType: 'wholesale'});
        ''')
        self.assertEqual(
            [(line['quantity'], line['unit_price'], line['total']) for line in out],
            [(0.139, 180, 25), (2, 162, 324)],
        )

    def test_rejected_lines_have_a_spanish_message(self):
        cases = {
            'half a piece': ('data.piece', {'quantity': 0.5}, 'enteras'),
            'half a box': ('data.piece', {'presentationId': 7, 'quantity': '1.5'}, 'enteras'),
            'half pieces by factor': ('data.piece', {'presentationId': 8}, 'enteras'),
            'zero': ('data.piece', {'quantity': 0}, 'mayor que cero'),
            'negative': ('data.piece', {'quantity': -1}, 'válida'),
            'text': ('data.ham', {'quantity': 'abc'}, 'válida'),
            'empty': ('data.ham', {'quantity': ''}, 'válida'),
            'huge': ('data.ham', {'quantity': '1000000000'}, 'grande'),
            'too small': ('data.ham', {'quantity': '0.0001'}, '0.001'),
            'amount on pieces': ('data.piece', {'amount': 25}, 'monto'),
            'amount with presentation': ('data.ham', {'presentationId': 9, 'amount': 25}, 'monto'),
            'amount too small': ('data.ham', {'amount': '0.05'}, 'no alcanza'),
            'amount zero': ('data.ham', {'amount': '0'}, 'monto válido'),
            'amount text': ('data.ham', {'amount': 'diez'}, 'monto válido'),
            'amount empty': ('data.ham', {'amount': ''}, 'monto válido'),
            'amount negative': ('data.ham', {'amount': '-5'}, 'monto válido'),
            'amount huge': ('data.ham', {'amount': '99999999999'}, 'grande'),
            'amount without price': ('{...data.ham, price: 0}', {'amount': 5}, 'precio'),
            'amount and quantity': ('data.ham', {'amount': 5, 'quantity': 1}, 'no ambos'),
            'unknown presentation': ('data.piece', {'presentationId': 999}, 'presentación'),
        }
        for name, (product, options, message) in cases.items():
            with self.subTest(name):
                out = self.run_cart(
                    f'return attempt(() => PosCart.addLine([], {product}, data.options));',
                    options=options,
                )
                self.assertIn(message, out.get('error', out))

    def test_set_quantity(self):
        out = self.run_cart('''
            const lines = PosCart.addLine([], data.piece);
            const copy = JSON.stringify(lines);
            const changed = PosCart.setQuantity(lines, 0, '3');
            return {unchanged: JSON.stringify(lines) === copy, changed,
                    half: attempt(() => PosCart.setQuantity(lines, 0, 1.5)),
                    zero: attempt(() => PosCart.setQuantity(lines, 0, 0)),
                    missing: attempt(() => PosCart.setQuantity(lines, 4, 1))};
        ''')
        self.assertTrue(out['unchanged'])
        line = out['changed'][0]
        self.assertEqual((line['quantity'], line['total'], line['tax_amount']), (3, 348, 48))
        self.assertIn('enteras', out['half']['error'])
        self.assertIn('mayor que cero', out['zero']['error'])
        self.assertIn('error', out['missing'])

    def test_set_quantity_on_amount_line(self):
        out = self.run_cart('''
            const lines = PosCart.addLine([], data.ham, {amount: 25});
            return {same: PosCart.setQuantity(lines, 0, '0,139')[0],
                    other: PosCart.setQuantity(lines, 0, '0.5')[0]};
        ''')
        self.assertEqual((out['same']['requested_amount'], out['same']['total']), (25, 25))
        self.assertEqual(
            (out['other']['requested_amount'], out['other']['total'], out['other']['unit_price']),
            (None, 90, 180),
        )

    def test_set_quantity_of_presentation_checks_whole_pieces(self):
        out = self.run_cart('''
            const lines = PosCart.addLine([], data.piece, {presentationId: 8, quantity: 2});
            return {odd: attempt(() => PosCart.setQuantity(lines, 0, 3)),
                    even: PosCart.setQuantity(lines, 0, 4)[0].total};
        ''')
        self.assertIn('enteras', out['odd']['error'])
        self.assertEqual(out['even'], 240)

    def test_offline_items(self):
        items = self.run_cart('''
            let lines = PosCart.addLine([], data.piece, {quantity: 2});
            lines = PosCart.addLine(lines, data.piece, {presentationId: 7});
            lines = PosCart.addLine(lines, data.ham, {amount: 25});
            lines = PosCart.addLine(lines, data.ham, {quantity: '1,25'});
            return PosCart.toOfflineItems(lines);
        ''')
        self.assertEqual(items, [
            {'product_id': 1, 'quantity': 2, 'sale_type': 'pos'},
            {'product_id': 1, 'presentation_id': 7, 'quantity': 1, 'sale_type': 'pos'},
            {'product_id': 2, 'quantity': 0.139, 'amount': 25, 'sale_type': 'pos'},
            {'product_id': 2, 'quantity': 1.25, 'sale_type': 'pos'},
        ])

    def test_each_line_keeps_the_sale_type_it_was_added_with(self):
        out = self.run_cart('''
            let lines = PosCart.addLine([], data.piece);
            lines = PosCart.addLine(lines, data.ham, {amount: 25, saleType: 'wholesale'});
            lines = PosCart.addLine(lines, data.piece, {presentationId: 8, quantity: 2,
                                                        saleType: 'wholesale'});
            const mixed = lines.map((line) => line.sale_type);
            const stepped = PosCart.setQuantity(lines, 0, 3).map((line) => line.sale_type);
            // La línea sumada toma el precio y el tipo del momento, como en el servidor.
            const merged = PosCart.addLine(lines, data.piece, {saleType: 'wholesale'});
            return {mixed, stepped, merged: [merged[0].sale_type, merged[0].total],
                    items: PosCart.toOfflineItems(lines).map((item) => item.sale_type)};
        ''')
        self.assertEqual(out['mixed'], ['pos', 'wholesale', 'wholesale'])
        self.assertEqual(out['stepped'], out['mixed'])
        self.assertEqual(out['items'], out['mixed'])
        self.assertEqual(out['merged'], ['wholesale', 208.8])

    def test_reprice_uses_the_sale_type_of_each_line(self):
        out = self.run_cart('''
            let lines = PosCart.addLine([], data.ham, {amount: 25});
            lines = PosCart.addLine(lines, data.ham, {quantity: 1});
            lines = PosCart.addLine(lines, data.piece, {presentationId: 7});
            lines = PosCart.addLine(lines, data.piece, {quantity: 2, saleType: 'wholesale'});
            const before = JSON.stringify(lines);
            const dearer = [{...data.ham, price: 200, wholesale_price: 190},
                            {...data.piece, price: 200, wholesale_price: 150}];
            const repriced = PosCart.reprice(lines, dearer);
            return {unchanged: JSON.stringify(lines) === before, amount: repriced[0],
                    original: lines[0], totals: repriced.map((line) => line.total),
                    same: PosCart.reprice(lines, [data.piece, data.ham])
                        .map((line) => line.total),
                    unknown: PosCart.reprice(lines, []).map((line) => line.total)};
        ''')
        self.assertTrue(out['unchanged'])
        self.assertEqual(out['amount'], out['original'])
        self.assertEqual(out['totals'], [25, 200, 2500, 300])
        self.assertEqual(out['same'], [25, 180, 2500, 208.8])
        self.assertEqual(out['unknown'], [25, 180, 2500, 208.8])

    def test_server_line_sale_type_is_inferred_from_the_cached_prices(self):
        out = self.run_cart('''
            const line = (fields) => ({id: 1, product_id: 2, presentation_id: null,
                quantity: 1, unit_label: 'kg', unit_price: 180, subtotal: 100,
                tax_amount: 16, total: 116, requested_amount: null, ...fields});
            const piece = {product_id: 1, unit_label: 'pza'};
            const box = {product_id: 1, presentation_id: 7, unit_price: 2500};
            const half = {product_id: 1, presentation_id: 8};
            const cases = [
                [line({unit_price: 180}), 'wholesale'],
                [line({unit_price: 162}), 'pos'],
                [line({unit_price: 162, requested_amount: 25}), 'pos'],
                [line({...piece, unit_price: 116}), 'wholesale'],
                [line({...piece, unit_price: 104.4}), 'pos'],
                [line({...half, unit_price: 54}), 'pos'],
                [line({...half, unit_price: 60}), 'wholesale'],
                // Con precio propio los dos coinciden: se usa el indicado.
                [line(box), 'wholesale'], [line(box), 'pos'],
                // El precio ya no es ninguno de los dos, o no se conoce el producto.
                [line({unit_price: 170}), 'wholesale'], [line({unit_price: 170}), 'pos'],
                [line({product_id: 99}), 'wholesale'],
                [line({...piece, presentation_id: 99}), 'wholesale'],
            ];
            return {inferred: cases.map(([item, current]) => PosCart.fromServerLine(
                        item, [data.piece, data.ham], current).sale_type),
                    byDefault: PosCart.fromServerLine(line({unit_price: 170}), [data.ham])
                        .sale_type};
        ''')
        self.assertEqual(out['inferred'], [
            'pos', 'wholesale', 'wholesale', 'pos', 'wholesale', 'wholesale', 'pos',
            'wholesale', 'pos', 'wholesale', 'pos', 'wholesale', 'wholesale',
        ])
        self.assertEqual(out['byDefault'], 'pos')

    def test_changed_line_to_bring_into_view(self):
        out = self.run_cart('''
            const lines = (...pairs) => pairs.map(([key, quantity]) => ({key, quantity}));
            const base = lines(['a', 1], ['b', 2], ['c', 3]);
            return [
                PosCart.changedLine([], base),
                PosCart.changedLine(base, [...base, ...lines(['d', 1])]),
                PosCart.changedLine(base, lines(['a', 2], ['b', 2], ['c', 3])),
                PosCart.changedLine(base, lines(['a', 1], ['c', 3])),
                PosCart.changedLine(base, lines(['a', 1], ['b', 2], ['c', 3])),
                PosCart.changedLine(base, []),
            ];
        ''')
        self.assertEqual(out, [2, 3, 0, -1, -1, -1])

    def test_old_cached_product_without_new_fields(self):
        line = self.run_cart('''
            const old = {id: 5, name: 'Antiguo', price: 10, tax_rate: 16, is_taxable: true};
            return PosCart.addLine([], old, {quantity: 2, saleType: 'wholesale'})[0];
        ''')
        self.assertEqual(
            (line['total'], line['unit_label'], line['allows_decimals']), (20, 'pza', False),
        )

    def test_server_line_becomes_a_local_line(self):
        out = self.run_cart('''
            const server = {id: 31, product_id: 2, presentation_id: null, product_name: 'Jamón',
                quantity: 0.139, unit_label: 'kg', allows_decimals: true, unit_price: 180,
                subtotal: 21.55, tax_amount: 3.45, total: 25, requested_amount: 25};
            const local = PosCart.fromServerLine(server, [data.ham]);
            const boxed = PosCart.fromServerLine(
                {...server, product_id: 1, presentation_id: 7, requested_amount: null,
                 quantity: 1, unit_price: 100, subtotal: 100, tax_amount: 16, total: 116},
                [data.piece]);
            const unknown = PosCart.fromServerLine(
                {...server, subtotal: 100, tax_amount: 16, total: 116}, []);
            return {local, factor: boxed.unit_factor, rate: unknown.tax_rate};
        ''')
        local = out['local']
        self.assertEqual(
            (local['key'], local['tax_rate'], local['total'], local['requested_amount']),
            ('srv-31', 16, 25, 25),
        )
        self.assertEqual((out['factor'], out['rate']), (24, 16))

    def test_find_by_code(self):
        out = self.run_cart('''
            const blank = {...data.piece, id: 3, barcode: '', sku: '', presentations: []};
            const products = [blank, data.piece, data.ham];
            const find = (code) => {
                const found = PosCart.findByCode(products, code);
                return found && [found.product.id, found.presentationId];
            };
            return [find(' box-24 '), find('soda-1'), find('JAM-9'), find('REF-1'),
                    find(''), find('nada')];
        ''')
        # REF-1 es SKU de la pieza y código de una presentación: gana la presentación.
        self.assertEqual(out, [[1, 7], [1, None], [2, None], [2, 9], None, None])

    def test_quantity_text(self):
        out = self.run_cart('''
            return [PosCart.formatQuantity(2), PosCart.formatQuantity(0.139),
                    PosCart.formatQuantity(100), PosCart.formatQuantity(0.5),
                    PosCart.describeQuantity({quantity: 0.25, unit_label: 'kg',
                                              presentation_id: null}),
                    PosCart.describeQuantity({quantity: 2, unit_label: 'Caja 24',
                                              presentation_id: 7}),
                    PosCart.describeQuantity({quantity: 1.5, unit_label: 'm3',
                                              presentation_id: null})];
        ''')
        self.assertEqual(
            out, ['2', '0.139', '100', '0.5', '0.25 kg', '2 × Caja 24', '1.5 m³'],
        )

    def test_capture_units(self):
        out = self.run_cart('''
            return [['kg', 'L', 'm', 'pza'].map((unit) => PosCart.captureUnitFor(unit)),
                    PosCart.readQuantity('250', {allowsDecimals: true, captureUnit: 'g'}),
                    PosCart.readQuantity('1500,4', {allowsDecimals: true, captureUnit: 'ml'}),
                    attempt(() => PosCart.readQuantity(
                        '0.4', {allowsDecimals: true, captureUnit: 'g'}))];
        ''')
        self.assertEqual(out[:3], [['g', 'ml', None, None], 0.25, 1.5])
        self.assertIn('0.001', out[3]['error'])

    def test_read_quantity_matches_the_server(self):
        rng = random.Random(20261201)
        texts = ['1', '1.0005', '2,5', '0.0005', '0.0004', '.5', '5.', '999999999.999',
                 '999999999.9995', '1000000000', '0', '0.000', '-1', 'abc', '', '1.2.3',
                 '1,000.5', 'NaN', 'Infinity']
        texts += [str(D(rng.randint(1, 10 ** 8)).scaleb(-rng.randint(0, 5)))
                  for _ in range(200)]
        cases = [[text, unit, capture] for text in texts
                 for unit, capture in (('kg', None), ('kg', 'g'), ('pza', None))]
        out = run_node('''
            return data.map(([text, unit, capture]) => attempt(() => PosCart.readQuantity(
                text, {allowsDecimals: unit === 'kg', captureUnit: capture})));
        ''', cases)
        for (text, unit, capture), result in zip(cases, out, strict=True):
            with self.subTest(text=text, unit=unit, capture=capture):
                try:
                    expected = parse_quantity(text, unit, capture)
                except QuantityError:
                    self.assertIn('error', result)
                else:
                    self.assertEqual(D(str(result.get('value'))), expected)


@skipUnless(shutil.which('node'), 'node no está instalado')
class OfflineMatchesServerTests(CartTestCase):
    """La caja sin conexión cobra lo mismo que el servidor, con su propia caché."""

    # (producto, presentación, cantidad, monto)
    STEPS = (
        ('ham', None, None, '25'), ('ham', None, '1,333', None), ('soda', None, 3, None),
        ('soda', 'box', 2, None), ('ham', None, None, '10.55'), ('soda', None, 4, None),
        ('ham', None, '0.0015', None),
    )

    # Menudeo y mayoreo en la misma venta, con una línea que se suma tras cambiar.
    MIXED_STEPS = (
        ('soda', None, 2, None, 'pos'), ('ham', None, None, '25', 'wholesale'),
        ('soda', 'box', 1, None, 'wholesale'), ('soda', None, 1, None, 'wholesale'),
        ('ham', None, '0.250', None, 'pos'),
    )

    def one_mode(self, sale_type):
        return [(*step, sale_type) for step in self.STEPS]

    def node_cart(self, steps):
        cache = self.client.get(reverse('sales:api_products_cache')).json()['products']
        steps = [
            {'productId': getattr(self, product).id,
             'presentationId': getattr(self, presentation).id if presentation else None,
             'quantity': quantity, 'amount': amount, 'saleType': sale_type}
            for product, presentation, quantity, amount, sale_type in steps
        ]
        return run_node('''
            let lines = [];
            for (const step of data.steps) {
                const product = data.cache.find((item) => item.id === step.productId);
                const options = {saleType: step.saleType, presentationId: step.presentationId};
                if (step.amount !== null) options.amount = step.amount;
                else options.quantity = step.quantity;
                lines = PosCart.addLine(lines, product, options);
            }
            return {totals: PosCart.totals(lines), items: PosCart.toOfflineItems(lines),
                    lines};
        ''', {'cache': cache, 'steps': steps})

    def server_cart(self, steps):
        for product, presentation, quantity, amount, sale_type in steps:
            fields = {'sale_type': sale_type}
            if presentation:
                fields['presentation_id'] = getattr(self, presentation).id
            if amount is None:
                fields['quantity'] = quantity
            else:
                fields['amount'] = amount
            cart = self.add_ok(getattr(self, product), **fields)['cart']
        return cart

    def test_same_lines_and_total_online_and_offline(self):
        fields = ('product_id', 'presentation_id', 'quantity', 'unit_label', 'unit_price',
                  'subtotal', 'tax_amount', 'total', 'requested_amount', 'allows_decimals')
        for sale_type in ('pos', 'wholesale'):
            with self.subTest(sale_type=sale_type):
                local = self.node_cart(self.one_mode(sale_type))
                server = self.server_cart(self.one_mode(sale_type))
                self.assertEqual(
                    [[line[field] for field in fields] for line in local['lines']],
                    [[line[field] for field in fields] for line in server['items']],
                )
                self.assertEqual(
                    local['totals'],
                    {key: server[key] for key in ('subtotal', 'tax', 'total')},
                )
                self.post('api_clear_cart')

    def test_mixed_sale_gives_the_same_total_tax_and_quantities(self):
        """Prueba de aceptación 7, con menudeo y mayoreo en la misma venta."""
        local = self.node_cart(self.MIXED_STEPS)
        self.server_cart(self.MIXED_STEPS)
        self.assertEqual(self.checkout(sale_type='pos').status_code, 200)
        online = Sale.objects.get()
        response = self.post('api_sync_offline', {'sales': [{
            'offline_id': 'offline_js_mixed', 'items': local['items'],
            'payment_method': 'cash', 'amount_paid': local['totals']['total'], 'change': 0,
            'sale_type': 'pos', 'charged_total': local['totals']['total'],
        }]})
        result = response.json()['results'][0]
        self.assertTrue(result['success'], result)
        offline = Sale.objects.get(pk=result['sale_id'])

        self.assertEqual((offline.total, offline.tax), (online.total, online.tax))
        self.assertEqual(offline.total, D(str(local['totals']['total'])))
        fields = ('product_id', 'presentation_id', 'quantity', 'base_quantity',
                  'unit_price', 'tax_amount', 'total', 'requested_amount')
        self.assertEqual(
            list(offline.items.order_by('id').values_list(*fields)),
            list(online.items.order_by('id').values_list(*fields)),
        )
        self.assertEqual(offline.notes, 'offline:offline_js_mixed')

    def test_queued_sale_syncs_without_difference(self):
        local = self.node_cart(self.one_mode('pos'))
        response = self.post('api_sync_offline', {'sales': [{
            'offline_id': 'offline_js_1', 'items': local['items'], 'payment_method': 'cash',
            'amount_paid': local['totals']['total'], 'change': 0, 'sale_type': 'pos',
            'charged_total': local['totals']['total'],
        }]})
        self.assertEqual(response.json()['results'][0]['success'], True, response.content)
        sale = Sale.objects.get()
        self.assertEqual(sale.total, D(str(local['totals']['total'])))
        self.assertEqual(sale.notes, 'offline:offline_js_1')
