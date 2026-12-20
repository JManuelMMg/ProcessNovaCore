"""Cálculo de líneas: Python y JavaScript deben dar el mismo resultado."""
import json
import random
import shutil
import subprocess
from decimal import Decimal as D
from unittest import skipUnless

from django.conf import settings
from django.test import SimpleTestCase

from apps.inventory.units import QuantityError
from apps.sales.pricing import line_amounts, quantity_for_amount

CASES_PATH = settings.BASE_DIR / 'tests' / 'pricing_cases.json'
JS_PATH = settings.BASE_DIR / 'static' / 'js' / 'pos-math.js'

# Entradas que ambos lenguajes deben rechazar: (precio, cantidad, tasa, monto).
INVALID_LINES = (
    ('-1', '1', '16', None),
    ('10', '-1', '16', None),
    ('10', '1', '-16', None),
    ('10', '1', '1000', None),
    ('abc', '1', '16', None),
    ('NaN', '1', '16', None),
    ('10', 'Infinity', '16', None),
    ('1e999999999', '1', '16', None),
    ('10000000000', '1', '16', None),
    ('10', '1000000000', '16', None),
    ('9999999999.99', '2', '16', None),
    ('10', '1', '16', '0'),
    ('10', '1', '16', '0.004'),
    ('10', '1', '16', '-5'),
    ('10', '1', '16', ''),
)
INVALID_AMOUNTS = (
    ('0.05', '180'), ('0', '180'), ('-5', '180'), ('10', '0'), ('10', '-1'),
    ('10', '0.004'), ('abc', '180'), ('10', 'NaN'), ('10000000000', '180'),
    ('9999999999.99', '0.01'),
)


def run_javascript(lines, amounts):
    """Calcula en node; lines y amounts son listas de textos."""
    script = (
        'require(process.argv[1]);'
        'const input = JSON.parse(require("fs").readFileSync(0, "utf8"));'
        'console.log(JSON.stringify({'
        'lines: input.lines.map(([unitPrice, quantity, taxRate, requestedAmount]) =>'
        ' PosMath.lineAmounts({unitPrice, quantity, taxRate, requestedAmount})),'
        'amounts: input.amounts.map(([amount, price]) =>'
        ' PosMath.quantityForAmount(amount, price))}));'
    )
    result = subprocess.run(
        ['node', '-e', script, str(JS_PATH)],
        input=json.dumps({'lines': lines, 'amounts': amounts}),
        capture_output=True, text=True, encoding='utf-8', timeout=60,
    )
    if result.returncode != 0:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout)


def python_line(price, quantity, rate, amount):
    return line_amounts(
        D(price), D(quantity), D(rate),
        requested_amount=None if amount is None else D(amount),
    )


def as_decimals(js_line):
    return tuple(D(str(js_line[key])) for key in ('subtotal', 'tax', 'total'))


class PricingTests(SimpleTestCase):
    def setUp(self):
        self.cases = json.loads(CASES_PATH.read_text(encoding='utf-8'))

    def test_cases_python(self):
        for case in self.cases:
            with self.subTest(case=case):
                result = python_line(case['price'], case['qty'], case['rate'], case['amount'])
                self.assertEqual(tuple(result), tuple(D(v) for v in case['expect']))
                self.assertTrue(all(v.as_tuple().exponent == -2 for v in result))

    @skipUnless(shutil.which('node'), 'node no está instalado')
    def test_cases_javascript(self):
        lines = [[c['price'], c['qty'], c['rate'], c['amount']] for c in self.cases]
        # Como texto y como número, que es como llegan en el navegador.
        numbers = [[None if v is None else float(v) for v in line] for line in lines]
        output = run_javascript(lines + numbers, [])['lines']
        for case, result in zip(self.cases * 2, output):
            with self.subTest(case=case):
                self.assertEqual(as_decimals(result), tuple(D(v) for v in case['expect']))
                self.assertIsInstance(result['total'], (int, float))

    def test_amount_to_quantity(self):
        self.assertEqual(quantity_for_amount(D('25'), D('180')), D('0.139'))

    def test_amount_too_small_or_invalid(self):
        for amount, price in (('0.05', '180'), ('0', '180'), ('-5', '180'), ('10', '0')):
            with self.assertRaises(QuantityError):
                quantity_for_amount(D(amount), D(price))

    def test_discount_reduces_total(self):
        self.assertEqual(line_amounts(D('116'), D('1'), D('16'), discount=D('58')).total, D('58.00'))

    def test_amount_line_total_is_exactly_the_amount(self):
        result = line_amounts(D('180'), D('0.139'), D('16'), requested_amount=D('25'))
        self.assertEqual(tuple(result), (D('21.55'), D('3.45'), D('25.00')))

    def test_invalid_lines_raise_quantity_error(self):
        for case in INVALID_LINES:
            if case[0] == 'abc' or case[3] == '':
                continue  # No se pueden expresar como Decimal.
            with self.subTest(case=case), self.assertRaises(QuantityError):
                python_line(*case)

    def test_invalid_amounts_raise_quantity_error(self):
        for amount, price in INVALID_AMOUNTS:
            if amount == 'abc':
                continue
            with self.subTest(amount=amount, price=price), self.assertRaises(QuantityError):
                quantity_for_amount(D(amount), D(price))

    def test_non_decimal_types_raise_quantity_error(self):
        for bad in (None, 1.5, '10', True, D('sNaN')):
            with self.subTest(bad=bad):
                for args in ((bad, D('1'), D('16')), (D('1'), bad, D('16')),
                             (D('1'), D('1'), bad)):
                    with self.assertRaises(QuantityError):
                        line_amounts(*args)
                with self.assertRaises(QuantityError):
                    line_amounts(D('1'), D('1'), D('16'), discount=bad)
                with self.assertRaises(QuantityError):
                    quantity_for_amount(bad, D('1'))
                with self.assertRaises(QuantityError):
                    quantity_for_amount(D('1'), bad)

    def test_invalid_discount_raises_quantity_error(self):
        for discount in ('-1', '116.01', 'NaN'):
            with self.subTest(discount=discount), self.assertRaises(QuantityError):
                line_amounts(D('116'), D('1'), D('16'), discount=D(discount))

    def test_integers_are_accepted(self):
        self.assertEqual(line_amounts(116, 1, 16).subtotal, D('100.00'))

    @skipUnless(shutil.which('node'), 'node no está instalado')
    def test_invalid_input_javascript_returns_null(self):
        lines = [list(case) for case in INVALID_LINES]
        lines += [[None, '1', '16', None], [True, '1', '16', None]]
        output = run_javascript(lines, [list(pair) for pair in INVALID_AMOUNTS])
        self.assertEqual(output['lines'], [None] * len(lines))
        self.assertEqual(output['amounts'], [None] * len(INVALID_AMOUNTS))

    @skipUnless(shutil.which('node'), 'node no está instalado')
    def test_python_and_javascript_agree(self):
        rng = random.Random(20261130)

        def value(maximum, places):
            return str(D(rng.randint(1, maximum)).scaleb(-places))

        lines = [
            # Límites: productos intermedios mayores que 2**53.
            ['9999999999.99', '1', '999.99', None],
            ['10.01', '999000999.999', '16', None],
            ['1', '1', '16', '9999999999.99'],
            # Medios exactos y entradas con más decimales de los guardados.
            ['0.01', '0.5', '0', None],
            ['1.005', '1', '16', None],
            ['10', '0.0005', '16', None],
            ['0.0000001', '1', '16', None],
        ]
        for _ in range(300):
            amount = value(10 ** 7, 2) if rng.random() < 0.3 else None
            lines.append([value(10 ** 8, rng.choice((2, 4))), value(10 ** 6, rng.choice((3, 5))),
                          rng.choice(('0', '8', '16', '10.5')), amount])
        amounts = [['0.09', '180'], ['0.01', '20'], ['9999999999.99', '10.01']]
        amounts += [[value(10 ** 7, 2), value(10 ** 6, 2)] for _ in range(300)]
        # La mitad como número para cubrir la conversión desde punto flotante.
        sent_lines = [[v if v is None or i % 2 else float(v) for v in line]
                      for i, line in enumerate(lines)]
        sent_amounts = [[v if i % 2 else float(v) for v in pair]
                        for i, pair in enumerate(amounts)]

        output = run_javascript(sent_lines, sent_amounts)

        for line, result in zip(lines, output['lines'], strict=True):
            with self.subTest(line=line):
                try:
                    expected = tuple(python_line(*line))
                except QuantityError:
                    self.assertIsNone(result)
                else:
                    self.assertEqual(as_decimals(result), expected)
        for (amount, price), result in zip(amounts, output['amounts'], strict=True):
            with self.subTest(amount=amount, price=price):
                try:
                    expected = quantity_for_amount(D(amount), D(price))
                except QuantityError:
                    self.assertIsNone(result)
                else:
                    self.assertEqual(D(str(result)), expected)
