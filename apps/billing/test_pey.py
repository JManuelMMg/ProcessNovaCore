import io
import json
from decimal import Decimal
from unittest import mock
from urllib.error import HTTPError, URLError

from django.test import SimpleTestCase, override_settings

from . import pey


def reply(body):
    return io.BytesIO(body if isinstance(body, bytes) else json.dumps(body).encode())


@override_settings(PEY_API_KEY='clave-secreta')
class PeyClientTests(SimpleTestCase):
    def create(self):
        return pey.create_link(Decimal('949.00'), 'https://x.test/ok', 'https://x.test/volver', '7')

    def test_create_link_sends_amount_and_key(self):
        answer = {'id': '01ABC', 'url': 'https://pay.pey.mx/01ABC'}
        with mock.patch.object(pey, 'urlopen', return_value=reply(answer)) as urlopen:
            self.assertEqual(self.create(), ('01ABC', 'https://pay.pey.mx/01ABC'))
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, 'https://api.pey.mx/payment-link/create')
        self.assertEqual(request.get_method(), 'POST')
        self.assertEqual(request.get_header('Authorization'), 'Bearer clave-secreta')
        self.assertEqual(json.loads(request.data), {
            'amount': 949.0, 'successUrl': 'https://x.test/ok', 'backUrl': 'https://x.test/volver',
            'clientReferenceId': '7', 'isMultiplePayments': False,
        })
        self.assertEqual(urlopen.call_args.kwargs['timeout'], 5)

    def test_get_link_reads_one_link(self):
        with mock.patch.object(pey, 'urlopen', return_value=reply({'status': 'PAID'})) as urlopen:
            self.assertEqual(pey.get_link('01ABC'), {'status': 'PAID'})
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, 'https://api.pey.mx/payment-link/01ABC')
        self.assertEqual(request.get_method(), 'GET')

    def test_errors_become_pey_error(self):
        failures = [
            {'side_effect': HTTPError('u', 401, 'no', {}, None)},
            {'side_effect': URLError('sin red')},
            {'side_effect': TimeoutError()},
            {'return_value': reply(b'<html>')},
            {'return_value': reply({'id': '01ABC'})},
            {'return_value': reply([1])},
        ]
        for failure in failures:
            with self.subTest(failure=failure), mock.patch.object(pey, 'urlopen', **failure):
                with self.assertRaises(pey.PeyError) as caught:
                    self.create()
                self.assertNotIn('clave-secreta', str(caught.exception))

    def test_key_with_stray_newline_never_reaches_the_message(self):
        # http.client mete la cabecera entera en el texto de este error.
        error = ValueError("Invalid header value b'Bearer clave-secreta\\n'")
        with mock.patch.object(pey, 'urlopen', side_effect=error):
            with self.assertRaises(pey.PeyError) as caught:
                self.create()
        self.assertNotIn('clave-secreta', str(caught.exception))

    def test_link_url_must_be_https(self):
        answer = {'id': '01ABC', 'url': 'javascript:alert(1)'}
        with mock.patch.object(pey, 'urlopen', return_value=reply(answer)):
            with self.assertRaises(pey.PeyError):
                self.create()
