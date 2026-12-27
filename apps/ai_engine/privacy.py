"""
Lo que sale hacia el proveedor del modelo no lleva datos personales de los clientes.

Sus nombres viajan como «Cliente-12» (12 es su id) y vuelven a ser nombres en la respuesta,
antes de guardarla o mostrarla. Correos, teléfonos, el texto de las notas y el vendedor
no viajan. Solo se reconoce el nombre completo tal como está en el expediente, sin
distinguir mayúsculas ni acentos.
"""
import re
import unicodedata

from apps.crm.models import Customer

# Claves de las herramientas que no se le mandan al modelo.
PRIVATE_KEYS = frozenset({
    'email', 'telefono', 'cliente_email', 'cliente_telefono', 'vendedor', 'contenido',
})
# Expedientes «de mostrador»: enmascararlos cambiaría palabras comunes.
GENERIC_NAMES = frozenset({
    'cliente', 'cliente general', 'cliente generico', 'general', 'mostrador',
    'publico general', 'publico en general',
})
EMAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
# Diez dígitos, juntos o en grupos; ni fechas ni códigos de barras.
PHONE = re.compile(r'(?<![\w-])(?:\+?52[ -]?)?(?:\d{10}|\d{2,3}[ -]\d{3,4}[ -]\d{4})(?![\w-])')
PLACEHOLDER = re.compile(r'\bCliente-(\d+)\b', re.IGNORECASE)


def _fold(text):
    """Minúsculas y sin acentos, del mismo largo que `text` (en forma NFC)."""
    return ''.join(unicodedata.normalize('NFD', char)[0].lower()[0] for char in text)


class Masker:
    def __init__(self, organization=None):
        self.names, self.ids = {}, {}
        rows = Customer.objects.for_org(organization).order_by('pk').values_list('pk', 'name')
        for pk, name in rows:
            name = unicodedata.normalize('NFC', (name or '').strip())
            key = _fold(name)
            if len(key) < 3 or key in GENERIC_NAMES:
                continue
            self.names[pk] = name
            self.ids.setdefault(key, pk)
        # Los más largos primero: «Ana López» antes que «Ana».
        keys = sorted(self.ids, key=len, reverse=True)
        self.pattern = re.compile(
            r'(?<!\w)(?:%s)(?!\w)' % '|'.join(map(re.escape, keys))) if keys else None

    def mask(self, text):
        text = unicodedata.normalize('NFC', text)
        text = PHONE.sub('[teléfono]', EMAIL.sub('[correo]', text))
        if not self.pattern:
            return text
        parts, end = [], 0
        for match in self.pattern.finditer(_fold(text)):
            parts += [text[end:match.start()], f'Cliente-{self.ids[match.group()]}']
            end = match.end()
        return ''.join(parts) + text[end:]

    def unmask(self, text):
        return PLACEHOLDER.sub(
            lambda match: self.names.get(int(match.group(1)), match.group()), text)

    def for_model(self, data):
        """Copia de lo que devolvió una herramienta, lista para mandarse."""
        if isinstance(data, dict):
            return {key: self.for_model(value) for key, value in data.items()
                    if key not in PRIVATE_KEYS}
        if isinstance(data, (list, tuple)):
            return [self.for_model(value) for value in data]
        return self.mask(data) if isinstance(data, str) else data
