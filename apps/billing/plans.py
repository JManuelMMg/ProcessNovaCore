"""El catálogo de planes, en un solo lugar: la portada, «Mi plan» y los límites leen de aquí.

Precios en pesos, con IVA incluido.
"""
from dataclasses import dataclass

# El plan anual cuesta diez meses.
ANNUAL_MONTHS = 10
TRIAL_DAYS = 14
GRACE_DAYS = 7
FOUNDER_SPOTS = 20
FOUNDER_MONTHS = 12
EXTRA_BRANCH_PRICE = 199
AI_QUESTIONS_PER_MONTH = 300
INSTALLATION_FROM = 2500
# Plan sin costo y sin vencimiento.
FREE = 'gratis'
# Sucursales durante la prueba, sea cual sea el plan.
TRIAL_BRANCHES = 5

# Funciones que no trae todo plan. Caja, inventario e historial de ventas vienen en todos.
FEATURES = {
    'purchases': 'Compras y proveedores',
    'customers': 'Clientes',
    'finance': 'Gastos e ingresos',
    'ai': 'Asistente IA',
    'logistics': 'Pedidos y envíos',
    'hr': 'Recursos humanos',
}
_NEGOCIO = frozenset({'purchases', 'customers', 'finance'})


@dataclass(frozen=True)
class Plan:
    key: str
    name: str
    monthly: int
    founder: int
    users: int | None  # None: sin límite
    branches: int
    features: frozenset
    support: str
    summary: str
    bullets: tuple
    recommended: bool = False

    @property
    def yearly(self):
        return self.monthly * ANNUAL_MONTHS

    @property
    def founder_yearly(self):
        return self.founder * ANNUAL_MONTHS


PLANS = {plan.key: plan for plan in (
    Plan(FREE, 'Gratis', 0, 0, 2, 4, frozenset(), 'correo',
         'La central y 3 sucursales, 2 usuarios', (
             'Caja: por pieza, kilo o monto, también sin internet',
             'Inventario e historial de ventas',
         )),
    Plan('tiendita', 'Tiendita', 299, 199, 4, 5, frozenset(), 'WhatsApp en 48 horas hábiles',
         '5 sucursales y 4 usuarios', (
             'Caja: por pieza, kilo o monto, también sin internet',
             'Inventario e historial de ventas',
         )),
    Plan('negocio', 'Negocio', 499, 399, 5, 10, _NEGOCIO, 'WhatsApp en 24 horas hábiles',
         '10 sucursales y 5 usuarios', (
             'Todo lo de Tiendita',
             'Compras y proveedores',
             'Clientes',
             'Gastos e ingresos',
         ), recommended=True),
    Plan('sucursales', 'Sucursales', 899, 699, None, 20, frozenset(FEATURES), 'WhatsApp el mismo día hábil',
         f'20 sucursales (extra: ${EXTRA_BRANCH_PRICE} al mes) y usuarios sin límite', (
             'Todo lo de Negocio',
             f'Asistente IA ({AI_QUESTIONS_PER_MONTH} preguntas al mes)',
             'Pedidos, envíos, rutas y paqueterías',
             'Expedientes, asistencia, vacaciones y nómina',
         )),
)}

# Solo sucursales extra se cobran aparte.
EXTRA_BRANCH_PLAN = 'sucursales'
# Planes que se vendieron antes: sus pagos conservan el nombre y dan acceso completo.
LEGACY_PLANS = {'basico': 'Básico', 'profesional': 'Profesional'}
