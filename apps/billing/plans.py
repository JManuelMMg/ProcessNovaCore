"""Precios en un solo lugar. MXN por un mes, IVA incluido."""
from decimal import Decimal

PLANS = {
    'basico': ('Básico', Decimal('949')),
    'profesional': ('Profesional', Decimal('1499')),
}
