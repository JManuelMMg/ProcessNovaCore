from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.password_validation import validate_password
from django import forms
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.utils.http import urlsafe_base64_encode
from django.utils.encoding import force_bytes
from django.conf import settings
from apps.inventory.profiles import BUSINESS_CHOICES, GENERAL
from .models import Organization, User, Membership, Branch, UserInvitation


INPUT_CLASS = 'field'


class UsernameRecoveryForm(forms.Form):
    email = forms.EmailField(
        label='Correo electrónico',
        widget=forms.EmailInput(attrs={'class': INPUT_CLASS}),
    )

    def clean_email(self):
        email = self.cleaned_data['email']
        if not User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('No existe ningún usuario asociado a este correo electrónico.')
        return email

    def send_username_email(self):
        import logging
        logger = logging.getLogger(__name__)
        
        email = self.cleaned_data['email']
        users = User.objects.filter(email__iexact=email)
        
        subject = 'Tu nombre de usuario en ProcessNova'
        site_url = settings.SITE_URL or 'http://localhost:8000'
        protocol = 'https' if site_url.startswith('https://') else 'http'
        domain = site_url.replace('http://', '').replace('https://', '')
        
        context = {
            'users': users,
            'protocol': protocol,
            'domain': domain,
        }
        
        message = render_to_string('registration/username_recovery_email.txt', context)
        
        try:
            send_mail(
                subject,
                message,
                settings.DEFAULT_FROM_EMAIL,
                [email],
                fail_silently=True,
            )
            logger.info('Email de recuperación de usuario enviado a %s', email)
        except Exception as e:
            logger.exception('Error al enviar email de recuperación de usuario a %s', email)
            # No fallamos, seguimos mostrando el mensaje de éxito al usuario
            pass


class CustomUserCreationForm(UserCreationForm):
    class Meta:
        model = User
        fields = ('username', 'email', 'first_name', 'last_name', 'password1', 'password2')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            # Un campo que ya declara su clase (las fichas de giros) la conserva.
            field.widget.attrs.setdefault('class', INPUT_CLASS)


def business_types_field() -> forms.MultipleChoiceField:
    """Las casillas de giros; las comparten el registro y la pantalla «Giros del negocio»."""
    return forms.MultipleChoiceField(
        choices=BUSINESS_CHOICES,
        label='Giros de tu negocio',
        widget=forms.CheckboxSelectMultiple(attrs={'class': 'sr-only'}),
        error_messages={'required': 'Elige al menos un giro.'},
    )


class BusinessTypesCleanMixin:
    def clean_business_types(self) -> list[str]:
        """Sin repetidos, en el orden del catálogo, y sin «general» si hay algún giro."""
        chosen = set(self.cleaned_data['business_types'])
        keys = [key for key, _ in BUSINESS_CHOICES if key in chosen]
        specific = [key for key in keys if key != GENERAL]
        return specific or keys


class BusinessTypesForm(BusinessTypesCleanMixin, forms.Form):
    business_types = business_types_field()


class OrganizationRegistrationForm(BusinessTypesCleanMixin, CustomUserCreationForm):
    acepta = forms.BooleanField(
        label='Aviso de privacidad y términos',
        error_messages={'required': 'Para crear tu cuenta, acepta el aviso de privacidad y los términos.'},
    )
    # Campo trampa: una persona no lo ve; los programas que llenan todo, sí.
    sitio_web = forms.CharField(required=False)
    business_types = business_types_field()
    organization_name = forms.CharField(max_length=255, label='Nombre de la empresa')
    rfc = forms.CharField(max_length=13, label='RFC')
    razon_social = forms.CharField(max_length=255, label='Razón social')
    regimen_fiscal = forms.CharField(max_length=100, label='Régimen fiscal', initial='612')
    codigo_postal = forms.CharField(max_length=10, label='Código postal')
    branch_name = forms.CharField(max_length=255, label='Nombre de sucursal principal', initial='Sucursal Principal')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        extra_fields = ['organization_name', 'rfc', 'razon_social', 'regimen_fiscal', 'codigo_postal', 'branch_name']
        for name in extra_fields:
            self.fields[name].widget.attrs.update({'class': INPUT_CLASS})
        # Lo que la pantalla le dice a quien se registra; los errores se muestran con estas etiquetas.
        labels = {
            'organization_name': 'Nombre comercial', 'branch_name': 'Sucursal principal',
            'first_name': 'Nombre', 'last_name': 'Apellido', 'username': 'Usuario',
            'email': 'Correo electrónico', 'password1': 'Contraseña', 'password2': 'Confirmar contraseña',
        }
        for name, label in labels.items():
            self.fields[name].label = label
        self.fields['username'].widget.attrs.update({'autocomplete': 'username', 'autocapitalize': 'none'})
        self.fields['email'].widget.attrs['autocomplete'] = 'email'
        self.fields['password1'].widget.attrs['autocomplete'] = 'new-password'
        self.fields['password2'].widget.attrs['autocomplete'] = 'new-password'

    def clean_sitio_web(self):
        if self.cleaned_data.get('sitio_web'):
            raise forms.ValidationError('No pudimos procesar tu registro.')
        return ''

    def clean_rfc(self):
        rfc = self.cleaned_data.get('rfc').upper()
        # No validamos aquí para manejarlo en la vista y ofrecer opciones
        return rfc


class ShortProfileForm(BusinessTypesCleanMixin, forms.Form):
    """Lo único que se pide después de entrar con Google."""
    organization_name = forms.CharField(
        max_length=255, label='Nombre del negocio', widget=forms.TextInput(attrs={'class': INPUT_CLASS}))
    business_types = business_types_field()
    acepta = forms.BooleanField(
        label='Aviso de privacidad y términos',
        error_messages={'required': 'Para crear tu cuenta, acepta el aviso de privacidad y los términos.'},
    )


class FiscalDataForm(forms.ModelForm):
    class Meta:
        model = Organization
        fields = ['rfc', 'razon_social', 'regimen_fiscal', 'codigo_postal']
        labels = {'rfc': 'RFC', 'razon_social': 'Razón social',
                  'regimen_fiscal': 'Régimen fiscal', 'codigo_postal': 'Código postal'}
        widgets = {name: forms.TextInput(attrs={'class': INPUT_CLASS}) for name in fields}
        error_messages = {'rfc': {'unique': 'Ese RFC ya está registrado en otra empresa.'}}

    def clean_rfc(self):
        # Vacío se guarda como NULL: varias empresas pueden no tener RFC todavía.
        return (self.cleaned_data.get('rfc') or '').strip().upper() or None


class UserInviteForm(forms.ModelForm):
    password1 = forms.CharField(widget=forms.PasswordInput(attrs={'class': INPUT_CLASS}), label='Contraseña')
    password2 = forms.CharField(widget=forms.PasswordInput(attrs={'class': INPUT_CLASS}), label='Confirmar contraseña')
    role = forms.ChoiceField(choices=Membership.ROLE_CHOICES, label='Rol',
                             widget=forms.Select(attrs={'class': INPUT_CLASS}))
    branch = forms.ModelChoiceField(
        queryset=Branch.objects.none(), required=False,
        widget=forms.Select(attrs={'class': INPUT_CLASS}),
        label='Sucursal asignada'
    )

    class Meta:
        model = User
        fields = ['username', 'email', 'first_name', 'last_name']
        widgets = {
            'username': forms.TextInput(attrs={'class': INPUT_CLASS}),
            'email': forms.EmailInput(attrs={'class': INPUT_CLASS}),
            'first_name': forms.TextInput(attrs={'class': INPUT_CLASS}),
            'last_name': forms.TextInput(attrs={'class': INPUT_CLASS}),
        }
        labels = {'first_name': 'Nombre', 'last_name': 'Apellidos'}

    def __init__(self, *args, organization=None, **kwargs):
        super().__init__(*args, **kwargs)
        if organization:
            self.fields['branch'].queryset = Branch.objects.for_org(organization).filter(is_active=True)

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('password1') != cleaned.get('password2'):
            raise forms.ValidationError('Las contraseñas no coinciden.')
        role = cleaned.get('role')
        if role != 'admin_central' and not cleaned.get('branch'):
            raise forms.ValidationError('Debes asignar una sucursal para este rol.')
        return cleaned

    def _post_clean(self):
        # Aquí self.instance ya tiene usuario y correo, para comparar parecido.
        super()._post_clean()
        password = self.cleaned_data.get('password1')
        if password:
            try:
                validate_password(password, self.instance)
            except forms.ValidationError as error:
                self.add_error('password1', error)

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data['password1'])
        if commit:
            user.save()
        return user


class EmailInviteForm(forms.ModelForm):
    class Meta:
        model = UserInvitation
        fields = ['email', 'first_name', 'last_name', 'role', 'branch']
        widgets = {
            'email': forms.EmailInput(attrs={'class': INPUT_CLASS}),
            'first_name': forms.TextInput(attrs={'class': INPUT_CLASS}),
            'last_name': forms.TextInput(attrs={'class': INPUT_CLASS}),
            'role': forms.Select(attrs={'class': INPUT_CLASS}),
            'branch': forms.Select(attrs={'class': INPUT_CLASS}),
        }
        labels = {'email': 'Correo electrónico', 'first_name': 'Nombre', 'last_name': 'Apellidos',
                  'role': 'Rol', 'branch': 'Sucursal asignada'}

    def __init__(self, *args, organization=None, **kwargs):
        super().__init__(*args, **kwargs)
        if organization:
            self.fields['branch'].queryset = Branch.objects.for_org(organization).filter(is_active=True)

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get('role')
        if role != 'admin_central' and not cleaned.get('branch'):
            raise forms.ValidationError('Debes asignar una sucursal para este rol.')
        if User.objects.filter(email=cleaned.get('email')).exists():
            raise forms.ValidationError('Ya existe un usuario con este correo.')
        return cleaned


class AcceptInviteForm(UserCreationForm):
    class Meta:
        model = User
        fields = ('username', 'password1', 'password2')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({'class': INPUT_CLASS})


class BranchForm(forms.ModelForm):
    class Meta:
        model = Branch
        fields = ['name', 'address', 'codigo_postal', 'phone', 'is_main']
        widgets = {
            'name': forms.TextInput(attrs={'class': INPUT_CLASS}),
            'address': forms.Textarea(attrs={'class': INPUT_CLASS, 'rows': 2}),
            'codigo_postal': forms.TextInput(attrs={'class': INPUT_CLASS}),
            'phone': forms.TextInput(attrs={'class': INPUT_CLASS}),
            'is_main': forms.CheckboxInput(attrs={'class': 'check block'}),
        }
        labels = {'name': 'Nombre', 'address': 'Dirección', 'codigo_postal': 'Código postal',
                  'phone': 'Teléfono', 'is_main': 'Es la sucursal principal'}
