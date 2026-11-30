from decimal import Decimal as D
from django.test import SimpleTestCase
from .units import UNITS, QuantityError, format_quantity, parse_quantity


class UnitTests(SimpleTestCase):
    def test_decimal_units(self):
        self.assertEqual({c for c, u in UNITS.items() if u.decimals}, {'kg', 'L', 'm', 'm3'})

    def test_capture_in_grams_and_millilitres(self):
        self.assertEqual(parse_quantity('250', 'kg', 'g'), D('0.250'))
        self.assertEqual(parse_quantity(500, 'L', 'ml'), D('0.500'))

    def test_comma_is_accepted(self):
        self.assertEqual(parse_quantity('0,250', 'kg'), D('0.250'))

    def test_rounds_half_up_to_three_places(self):
        self.assertEqual(parse_quantity('1.2345', 'kg'), D('1.235'))

    def test_invalid_input(self):
        for raw in ('', 'abc', 'NaN', 'Infinity', '-1', '0', '0.0001', '1e20', None):
            with self.assertRaises(QuantityError, msg=repr(raw)):
                parse_quantity(raw, 'kg')

    def test_pieces_must_be_whole(self):
        with self.assertRaises(QuantityError):
            parse_quantity('0.5', 'pza')

    def test_capture_unit_must_match_base(self):
        with self.assertRaises(QuantityError):
            parse_quantity('250', 'L', 'g')

    def test_format_strips_zeros(self):
        self.assertEqual([format_quantity(D(v)) for v in ('2.000', '0.139', '100.500')], ['2', '0.139', '100.5'])
