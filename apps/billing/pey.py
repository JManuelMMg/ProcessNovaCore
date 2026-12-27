"""Lo único que habla con pey.mx (https://docs.pey.mx)."""
import json
from decimal import Decimal
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from django.conf import settings

API = 'https://api.pey.mx'
# El webhook debe responder en 15 s y consulta a pey antes de hacerlo.
TIMEOUT = 5


class PeyError(Exception):
    """pey no contestó o contestó algo que no sirve."""


def _call(method: str, path: str, body: dict | None = None) -> dict:
    request = Request(
        API + path, method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={
            'Authorization': f'Bearer {settings.PEY_API_KEY}',
            'Accept': 'application/json',
            'Content-Type': 'application/json',
            'User-Agent': 'ProcessNova',
        },
    )
    try:
        with urlopen(request, timeout=TIMEOUT) as response:
            answer = json.load(response)
    except (OSError, HTTPException, ValueError) as error:
        # Solo el tipo y el código: el texto de algunos errores trae la cabecera con la clave.
        reason = f'HTTP {error.code}' if isinstance(error, HTTPError) else type(error).__name__
        raise PeyError(f'{method} {path}: {reason}') from None
    if not isinstance(answer, dict):
        raise PeyError(f'{method} {path}: respuesta inesperada')
    return answer


def create_link(amount: Decimal, success_url: str, back_url: str, reference: str) -> tuple[str, str]:
    answer = _call('POST', '/payment-link/create', {
        'amount': float(amount), 'successUrl': success_url, 'backUrl': back_url,
        'clientReferenceId': reference, 'isMultiplePayments': False,
    })
    link_id, url = answer.get('id'), answer.get('url')
    # La dirección termina en un enlace de la página: solo https.
    if not (isinstance(link_id, str) and link_id and isinstance(url, str) and url.startswith('https://')):
        raise PeyError('pey no devolvió un link de pago válido')
    return link_id, url


def get_link(link_id: str) -> dict:
    return _call('GET', f'/payment-link/{quote(link_id, safe="")}')
