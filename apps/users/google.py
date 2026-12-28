"""Entrar con Google (OpenID Connect, flujo de código) sin dependencias nuevas."""
import base64
import json
import logging
import re
import secrets
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache

from apps.billing.services import start_trial
from apps.inventory.profiles import apply_profiles
from core.views import record_acceptance

from .forms import ShortProfileForm
from .models import Branch, Membership, Organization, User

logger = logging.getLogger(__name__)

# Galletas propias y «Lax»: la de sesión es «Strict» y no viaja al volver desde Google.
STATE_COOKIE = 'pn_google'
NEW_COOKIE = 'pn_google_new'


def enabled():
    return bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)


def _set_cookie(request, response, name, data, max_age):
    response.set_signed_cookie(name, json.dumps(data), salt=name, max_age=max_age,
                               httponly=True, samesite='Lax', secure=request.is_secure())


def _read_cookie(request, name, max_age):
    raw = request.get_signed_cookie(name, default=None, salt=name, max_age=max_age)
    return json.loads(raw) if raw else None


def _redirect_uri(request):
    return request.build_absolute_uri(reverse('google_callback'))


@never_cache
def start(request):
    if not enabled():
        raise Http404
    attempt = {'state': secrets.token_urlsafe(24), 'nonce': secrets.token_urlsafe(24)}
    response = redirect('https://accounts.google.com/o/oauth2/v2/auth?' + urlencode({
        'client_id': settings.GOOGLE_CLIENT_ID, 'redirect_uri': _redirect_uri(request),
        'response_type': 'code', 'scope': 'openid email profile', 'prompt': 'select_account',
        **attempt,
    }))
    _set_cookie(request, response, STATE_COOKIE, attempt, 600)
    return response


def _claims(request, attempt):
    """Cambia el código por lo que Google afirma de la persona; `None` si algo no cuadra."""
    body = urlencode({
        'code': request.GET.get('code', ''), 'client_id': settings.GOOGLE_CLIENT_ID,
        'client_secret': settings.GOOGLE_CLIENT_SECRET, 'redirect_uri': _redirect_uri(request),
        'grant_type': 'authorization_code',
    }).encode()
    try:
        with urlopen(Request('https://oauth2.googleapis.com/token', data=body), timeout=10) as answer:
            payload = json.load(answer)['id_token'].split('.')[1]
        # La respuesta llega de Google por TLS, así que no hace falta verificar la firma
        # (OpenID Connect Core 3.1.3.7); sí para quién es, de quién y hasta cuándo.
        claims = json.loads(base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4)))
        ok = (claims['iss'] in ('https://accounts.google.com', 'accounts.google.com')
              and claims['aud'] == settings.GOOGLE_CLIENT_ID and claims['exp'] > time.time()
              and claims['nonce'] == attempt['nonce'] and claims['email_verified'] is True
              and claims['email'])
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        logger.warning('No se pudo completar el inicio con Google', exc_info=True)
        return None
    return claims if ok else None


def _continue(request, url):
    """Página puente: la siguiente visita ya sale de aquí y lleva la sesión «Strict»."""
    return render(request, 'registration/google_continue.html', {'url': url})


@never_cache
def callback(request):
    if not enabled():
        raise Http404
    attempt = _read_cookie(request, STATE_COOKIE, 600)
    claims = None
    if attempt and secrets.compare_digest(attempt['state'].encode(), request.GET.get('state', '').encode()):
        claims = _claims(request, attempt)
    if claims is None:
        messages.error(request, 'No pudimos entrar con Google. Inténtalo de nuevo.')
        response = _continue(request, reverse('login'))
    else:
        response = _enter(request, claims)
    response.delete_cookie(STATE_COOKIE, samesite='Lax')
    return response


def _enter(request, claims):
    email = claims['email'].lower()
    found = list(User.objects.filter(email__iexact=email)[:2])
    if not found:
        response = _continue(request, reverse('google_complete'))
        _set_cookie(request, response, NEW_COOKIE, {
            'email': email, 'first_name': claims.get('given_name', '')[:150],
            'last_name': claims.get('family_name', '')[:150],
        }, 1800)
        return response
    user = found[0]
    # Soporte, segundo paso y correos repetidos siguen entrando solo con contraseña.
    if len(found) > 1 or not user.is_active or user.is_staff or user.is_superuser or user.two_factor_enabled:
        messages.error(request, 'Esta cuenta entra con usuario y contraseña.')
        return _continue(request, reverse('login'))
    login(request, user, backend='django.contrib.auth.backends.ModelBackend')
    return _continue(request, reverse('dashboard'))


def _free_username(email):
    base = re.sub(r'[^\w.+-]', '', email.split('@')[0])[:140] or 'usuario'
    username, number = base, 1
    while User.objects.filter(username__iexact=username).exists():
        number += 1
        username = f'{base}{number}'
    return username


@never_cache
def complete(request):
    person = _read_cookie(request, NEW_COOKIE, 1800) if enabled() else None
    if not person or User.objects.filter(email__iexact=person['email']).exists():
        return redirect('register')
    form = ShortProfileForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            org = Organization.objects.create(
                name=form.cleaned_data['organization_name'], rfc=None,
                business_types=form.cleaned_data['business_types'],
            )
            Branch.objects.create(organization=org, name='Sucursal Principal', is_main=True)
            user = User(username=_free_username(person['email']), email_verified_at=timezone.now(), **person)
            user.set_unusable_password()
            user.save()
            Membership.objects.create(user=user, organization=org, role='admin_central')
            apply_profiles(org, org.business_types)
            start_trial(org)
            record_acceptance(request, user, org)
        login(request, user, backend='django.contrib.auth.backends.ModelBackend')
        messages.success(request, f'¡Bienvenido a ProcessNova! Tu empresa {org.name} ha sido creada.')
        response = redirect('dashboard')
        response.delete_cookie(NEW_COOKIE, samesite='Lax')
        return response
    return render(request, 'registration/google_complete.html', {'form': form, 'person': person})
