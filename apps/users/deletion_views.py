"""Pantallas para eliminar la cuenta (`apps.users.deletion`)."""
from django import forms
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache

from . import deletion
from .models import AccountDeletion, User

SALT = 'eliminar-cuenta'
LINK_SECONDS = 3600


class DeletionForm(forms.Form):
    rating = forms.TypedChoiceField(choices=AccountDeletion.RATINGS, coerce=int, required=False, empty_value=None)
    reason = forms.ChoiceField(choices=[('', 'Elige un motivo'), *AccountDeletion.REASONS], required=False)
    comment = forms.CharField(max_length=500, required=False)
    password = forms.CharField(required=False, strip=False)
    business_name = forms.CharField(required=False)

    def __init__(self, user, organization, data=None):
        super().__init__(data)
        self.user, self.organization = user, organization

    def clean(self):
        data = super().clean()
        if self.organization and data.get('business_name', '').casefold() != self.organization.name.strip().casefold():
            self.add_error('business_name', 'Escribe el nombre del negocio tal como aparece.')
        if self.user.has_usable_password() and not self.user.check_password(data.get('password', '')):
            self.add_error('password', 'La contraseña no es correcta.')
        return data

    def survey(self):
        return {key: self.cleaned_data[key] for key in ('rating', 'reason', 'comment')}


def _refuse_support(user):
    if user.is_staff or user.is_superuser:
        raise PermissionDenied('Las cuentas de soporte se dan de baja desde la consola.')


def _finish(request, user, survey):
    record = deletion.request_deletion(user, survey)
    logout(request)
    request.session['deleted_kind'] = record.kind
    return redirect('account_deleted')


@login_required
@never_cache
def delete_account(request):
    user = request.user
    _refuse_support(user)
    organization = request.organization if deletion.removes_business(user) else None
    form = DeletionForm(user, organization, request.POST or None)
    context = {'form': form, 'organization': organization, 'days': deletion.GRACE_DAYS,
               'has_password': user.has_usable_password()}
    if request.method == 'POST' and form.is_valid():
        if user.has_usable_password():
            return _finish(request, user, form.survey())
        token = signing.dumps({'user': user.pk, 'email': user.email, 'survey': form.survey()}, salt=SALT)
        url = request.build_absolute_uri(reverse('delete_account_confirm', args=[token]))
        try:
            deletion.send_email(
                user.email, 'Confirma que quieres eliminar tu cuenta',
                f'Para eliminar tu cuenta de ProcessNova abre este enlace (vale 1 hora):\n\n{url}\n\n'
                'Si no lo pediste, ignora este correo.')
            context['sent_to'] = user.email
        except Exception:
            context['mail_failed'] = True
    return render(request, 'users/delete_account.html', context)


@never_cache
def confirm(request, token):
    """El enlace del correo. Abrirlo no borra: hay que pulsar el botón."""
    try:
        data = signing.loads(token, salt=SALT, max_age=LINK_SECONDS)
    except signing.BadSignature:
        data = None
    user = data and User.objects.filter(pk=data['user'], email=data['email'], is_active=True).first()
    if user:
        _refuse_support(user)
        if request.method == 'POST':
            return _finish(request, user, data['survey'])
    return render(request, 'users/delete_account_confirm.html', {'valid': bool(user), 'days': deletion.GRACE_DAYS})


def deleted(request):
    return render(request, 'users/account_deleted.html',
                  {'kind': request.session.get('deleted_kind'), 'days': deletion.GRACE_DAYS})
