"""El diseño del ticket de cada negocio."""
import base64
import io

from django import forms
from PIL import Image

PARTS = (
    ('show_razon_social', 'Razón social'),
    ('show_rfc', 'RFC'),
    ('show_address', 'Dirección de la sucursal'),
    ('show_phone', 'Teléfono'),
    ('show_cashier', 'Quién atendió'),
    ('show_customer', 'Cliente'),
    ('show_tax', 'Impuestos incluidos'),
)
DEFAULTS = {
    'header_message': '',
    'footer_message': '¡Gracias por su compra!',
    'logo': '',
    'paper': '80',
    **{name: True for name, _ in PARTS},
}
MAX_LOGO_BYTES = 2 * 1024 * 1024
# 48 mm de una impresora térmica a 203 ppp.
LOGO_SIZE = (384, 200)


def ticket_config(organization):
    return {**DEFAULTS, **(organization.ticket_settings or {})}


def _as_data_url(upload):
    """El logo se guarda reducido en la base: los archivos subidos se pierden en cada despliegue."""
    upload.seek(0)
    image = Image.open(upload)
    image.thumbnail(LOGO_SIZE)
    buffer = io.BytesIO()
    image.convert('LA').save(buffer, 'PNG', optimize=True)
    return 'data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode()


class TicketDesignForm(forms.Form):
    logo = forms.ImageField(label='Logo', required=False, help_text='PNG o JPG de hasta 2 MB.')
    remove_logo = forms.BooleanField(label='Quitar el logo', required=False)
    header_message = forms.CharField(label='Mensaje arriba', required=False, max_length=120)
    footer_message = forms.CharField(label='Mensaje al final', required=False, max_length=200,
                                     widget=forms.Textarea(attrs={'rows': 3}))
    paper = forms.ChoiceField(label='Ancho del papel', choices=[('80', '80 mm'), ('58', '58 mm')])

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, label in PARTS:
            self.fields[name] = forms.BooleanField(label=label, required=False)
        for name, field in self.fields.items():
            if not isinstance(field, forms.BooleanField):
                field.widget.attrs['class'] = 'field'

    def clean_logo(self):
        logo = self.cleaned_data.get('logo')
        if logo and logo.size > MAX_LOGO_BYTES:
            raise forms.ValidationError('La imagen pesa más de 2 MB.')
        return logo

    def part_fields(self):
        return [self[name] for name, _ in PARTS]

    def settings(self, current):
        data = self.cleaned_data
        logo = '' if data['remove_logo'] else current['logo']
        if data.get('logo'):
            logo = _as_data_url(data['logo'])
        return {
            **{name: data[name] for name, _ in PARTS},
            'header_message': data['header_message'],
            'footer_message': data['footer_message'],
            'paper': data['paper'],
            'logo': logo,
        }


def offline_ticket_header(organization, branch, user):
    """Lo que la caja necesita para imprimir sin red, ya filtrado según el diseño."""
    cfg = ticket_config(organization)
    lines = [cfg['header_message']]
    if cfg['show_razon_social']:
        lines.append(organization.razon_social)
    if cfg['show_rfc'] and organization.rfc:
        lines.append(f'RFC {organization.rfc}')
    if branch:
        lines.append(f'Sucursal {branch.name}')
        if cfg['show_address']:
            city = ', '.join(part for part in (branch.city, branch.state) if part)
            lines += [branch.address, city]
    phone = (branch.phone if branch else '') or organization.phone
    if cfg['show_phone'] and phone:
        lines.append(f'Tel. {phone}')
    return {
        'name': organization.name,
        'lines': [line for line in lines if line],
        'cashier': (user.get_full_name() or user.username) if cfg['show_cashier'] else '',
        'show_customer': cfg['show_customer'],
        'footer': cfg['footer_message'],
        'logo': cfg['logo'],
        'paper': cfg['paper'],
    }
