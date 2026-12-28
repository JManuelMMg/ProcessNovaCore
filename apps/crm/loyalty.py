"""Puntos: se ganan al comprar y se canjean a mano por lo que el negocio decida."""
from decimal import ROUND_DOWN, Decimal

from django.db.models import F, Value
from django.db.models.functions import Greatest

from apps.sales.models import CustomerLoyalty, LoyaltyProgram


def program(organization):
    return LoyaltyProgram.objects.for_org(organization).filter(is_active=True).first()


def _points(current, amount) -> int:
    return int((Decimal(amount) * current.points_per_peso).to_integral_value(rounding=ROUND_DOWN))


def account(customer, current):
    row, _ = CustomerLoyalty.objects.get_or_create(
        organization=customer.organization, customer=customer, program=current)
    return row


def earn(sale):
    current = program(sale.organization) if sale.customer else None
    points = _points(current, sale.total) if current else 0
    if points:
        CustomerLoyalty.objects.filter(pk=account(sale.customer, current).pk).update(
            points_balance=F('points_balance') + points,
            total_points_earned=F('total_points_earned') + points)


def adjust_for_return(sale, refunded_before, refunded_after):
    current = program(sale.organization) if sale.customer else None
    if not current:
        return
    lost = (_points(current, sale.total - Decimal(refunded_before))
            - _points(current, max(Decimal('0'), sale.total - Decimal(refunded_after))))
    if lost > 0:
        CustomerLoyalty.objects.filter(customer=sale.customer, program=current).update(
            points_balance=Greatest(F('points_balance') - lost, Value(0)))


def redeem(customer, points: int) -> bool:
    """Resta los puntos solo si alcanzan."""
    current = program(customer.organization)
    if not current or points <= 0:
        return False
    return bool(CustomerLoyalty.objects.filter(
        customer=customer, program=current, points_balance__gte=points,
    ).update(points_balance=F('points_balance') - points,
             total_points_redeemed=F('total_points_redeemed') + points))
