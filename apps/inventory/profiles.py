"""Perfiles de giro: qué le deja listo cada tipo de negocio y cómo se combinan varios.

Son datos en código, como el catálogo de unidades. La organización solo guarda la lista de
claves (`Organization.business_types`); aquí se decide lo que cada clave aporta.
"""
import unicodedata
from dataclasses import dataclass

from .units import UNIT_CHOICES

GENERAL = 'general'
FEATURED_GROUP = 'Para tu negocio'
OTHER_GROUP = 'Todas'


@dataclass(frozen=True)
class Profile:
    key: str
    label: str
    # (nombre de la categoría, código de la unidad sugerida)
    categories: tuple[tuple[str, str], ...]
    featured_units: tuple[str, ...]
    presentations: tuple[str, ...]


@dataclass(frozen=True)
class MergedProfile:
    keys: tuple[str, ...]
    categories: tuple[tuple[str, str], ...]
    featured_units: tuple[str, ...]
    presentations: tuple[str, ...]


PROFILES: dict[str, Profile] = {profile.key: profile for profile in (
    Profile(
        'abarrotes', 'Abarrotes',
        (
            ('Abarrotes secos', 'pza'), ('Bebidas', 'pza'), ('Botanas y dulces', 'pza'),
            ('Enlatados y conservas', 'pza'), ('Granos y semillas', 'kg'), ('Aceites', 'L'),
            ('Limpieza del hogar', 'pza'), ('Cuidado personal', 'pza'),
        ),
        ('pza', 'kg', 'L', 'paquete', 'caja'),
        ('Caja', 'Paquete', 'Reja', 'Cartón'),
    ),
    Profile(
        'ferreteria', 'Ferretería / tlapalería',
        (
            ('Herramienta manual', 'pza'), ('Herramienta eléctrica', 'pza'),
            ('Tornillería y fijación', 'pza'), ('Plomería', 'pza'), ('Material eléctrico', 'pza'),
            ('Cable y cordón', 'm'), ('Pinturas y solventes', 'L'), ('Cerrajería', 'pza'),
            ('Adhesivos y selladores', 'pza'),
        ),
        ('pza', 'm', 'L', 'kg', 'rollo', 'juego', 'caja'),
        ('Caja', 'Ciento', 'Rollo', 'Galón', 'Cubeta'),
    ),
    Profile(
        'cremeria', 'Cremería',
        (
            ('Quesos', 'kg'), ('Crema y mantequilla', 'kg'), ('Leche y yogurt', 'L'),
            ('Embutidos frescos', 'kg'), ('Huevo', 'kg'),
        ),
        ('kg', 'pza', 'L', 'paquete'),
        ('Paquete', 'Cartón', 'Charola', 'Medio kilo'),
    ),
    Profile(
        'fruteria', 'Frutería / verdulería',
        (
            ('Frutas', 'kg'), ('Verduras', 'kg'), ('Chiles y hierbas', 'manojo'),
            ('Frutos secos y semillas', 'kg'),
        ),
        ('kg', 'manojo', 'pza', 'bolsa', 'caja'),
        ('Caja', 'Bolsa', 'Costal', 'Charola', 'Reja'),
    ),
    Profile(
        'carniceria', 'Carnicería',
        (
            ('Res', 'kg'), ('Cerdo', 'kg'), ('Pollo', 'kg'), ('Pescados y mariscos', 'kg'),
            ('Chorizo y longaniza', 'kg'), ('Menudencias', 'kg'),
        ),
        ('kg', 'pza', 'paquete'),
        ('Paquete', 'Charola', 'Medio kilo'),
    ),
    Profile(
        'papeleria', 'Papelería / mercería',
        (
            ('Escolar', 'pza'), ('Oficina', 'pza'), ('Papel y cartón', 'pza'),
            ('Arte y manualidades', 'pza'), ('Telas y listones', 'm'), ('Hilos y botones', 'pza'),
        ),
        ('pza', 'm', 'paquete', 'rollo', 'juego', 'caja', 'par'),
        ('Paquete', 'Caja', 'Rollo', 'Juego'),
    ),
    Profile(
        'farmacia', 'Farmacia',
        (
            ('Medicamentos', 'caja'), ('Material de curación', 'pza'),
            ('Vitaminas y suplementos', 'pza'), ('Higiene y cuidado personal', 'pza'),
            ('Bebé', 'pza'), ('Perfumería', 'pza'),
        ),
        ('pza', 'caja', 'paquete'),
        ('Caja', 'Blíster', 'Frasco'),
    ),
    Profile(
        'materias_primas', 'Materias primas',
        (
            ('Harinas y féculas', 'kg'), ('Azúcares y endulzantes', 'kg'),
            ('Chocolates y coberturas', 'kg'), ('Especias y condimentos', 'kg'),
            ('Aditivos y colorantes', 'kg'), ('Aceites y grasas', 'L'),
            ('Empaques y desechables', 'pza'),
        ),
        ('kg', 'L', 'saco', 'bolsa', 'pza'),
        ('Saco', 'Bolsa', 'Cubeta', 'Garrafa'),
    ),
    Profile(
        'jarceria', 'Jarcería',
        (
            ('Escobas y trapeadores', 'pza'), ('Cubetas y botes', 'pza'), ('Limpiadores', 'L'),
            ('Desechables', 'paquete'), ('Cuerdas y mecates', 'm'), ('Hogar y cocina', 'pza'),
        ),
        ('pza', 'paquete', 'L', 'kg', 'm'),
        ('Docena', 'Ciento', 'Paquete', 'Caja', 'Galón', 'Garrafa'),
    ),
    Profile(
        'refaccionaria', 'Refaccionaria',
        (
            ('Aceites y lubricantes', 'L'), ('Filtros', 'pza'), ('Frenos', 'juego'),
            ('Encendido y bujías', 'pza'), ('Suspensión y dirección', 'pza'), ('Baterías', 'pza'),
            ('Líquidos y aditivos', 'L'), ('Eléctrico y focos', 'pza'), ('Accesorios', 'pza'),
        ),
        ('pza', 'juego', 'par', 'L', 'caja'),
        ('Caja', 'Juego', 'Cubeta', 'Garrafa'),
    ),
    Profile(
        'materiales', 'Materiales de construcción',
        (
            ('Cemento, cal y yeso', 'saco'), ('Varilla y alambrón', 'pza'),
            ('Arena y grava', 'm3'), ('Block y tabique', 'pza'), ('Tubería y conexiones', 'pza'),
            ('Pintura e impermeabilizante', 'L'), ('Tablaroca y plafón', 'pza'),
            ('Malla y herrería', 'm'),
        ),
        ('saco', 'pza', 'm3', 'm', 'kg', 'rollo'),
        ('Tonelada', 'Millar', 'Ciento', 'Cubeta', 'Rollo'),
    ),
    Profile(GENERAL, 'Otro / general', (), (), ('Caja', 'Paquete')),
)}

BUSINESS_CHOICES: list[tuple[str, str]] = [(key, profile.label) for key, profile in PROFILES.items()]


def normalize_name(text: str) -> str:
    """Para comparar nombres: sin acentos, sin mayúsculas y sin espacios de más."""
    stripped = ''.join(
        char for char in unicodedata.normalize('NFKD', str(text)) if not unicodedata.combining(char)
    )
    return ' '.join(stripped.split()).casefold()


def _known_keys(keys) -> tuple[str, ...]:
    """Las claves conocidas, sin repetir y en el orden recibido.

    La lista viene de la base de datos: si alguien la editó a mano o se quitó un giro del código,
    lo desconocido se ignora en vez de romper la pantalla.
    """
    if not isinstance(keys, (list, tuple)):
        return ()
    known: dict[str, None] = {}
    for key in keys:
        if isinstance(key, str) and key in PROFILES:
            known.setdefault(key)
    return tuple(known)


def merge(keys) -> MergedProfile:
    """Une los perfiles de `keys` sin repetir; si un nombre se repite, gana el primer perfil."""
    known = _known_keys(keys)
    categories: dict[str, tuple[str, str]] = {}
    featured: dict[str, None] = {}
    presentations: dict[str, None] = {}
    for key in known:
        profile = PROFILES[key]
        for name, unit in profile.categories:
            categories.setdefault(normalize_name(name), (name, unit))
        for unit in profile.featured_units:
            featured.setdefault(unit)
        for name in profile.presentations:
            presentations.setdefault(name)
    return MergedProfile(known, tuple(categories.values()), tuple(featured), tuple(presentations))


def apply_profiles(organization, keys) -> list:
    """Crea las categorías de esos giros que la organización aún no tiene.

    No cambia ni borra las que existen, así que se puede llamar las veces que haga falta.
    Devuelve las categorías creadas en esta llamada.
    """
    # Aquí adentro: los formularios importan este módulo para leer las opciones.
    from .models import Category

    existing = {
        normalize_name(name)
        for name in Category.objects.for_org(organization).values_list('name', flat=True)
    }
    created = []
    for name, unit in merge(keys).categories:
        if normalize_name(name) in existing:
            continue
        # get_or_create absorbe un doble envío que llegue al mismo tiempo.
        category, was_created = Category.objects.get_or_create(
            organization=organization, name=name, defaults={'default_unit': unit},
        )
        if was_created:
            created.append(category)
    return created


def ordered_unit_choices(keys) -> list:
    """Opciones del selector de unidad: las del negocio primero.

    Sin unidades destacadas devuelve la lista de siempre; con ellas, dos grupos.
    """
    featured = merge(keys).featured_units
    if not featured:
        return list(UNIT_CHOICES)
    labels = dict(UNIT_CHOICES)
    first = [(code, labels[code]) for code in featured]
    rest = [(code, label) for code, label in UNIT_CHOICES if code not in featured]
    return [(FEATURED_GROUP, first), (OTHER_GROUP, rest)]
