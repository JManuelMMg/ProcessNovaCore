"""Fiado. Quien escribe debe tener bloqueado al cliente dentro de una transacción."""
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

from apps.finance.models import Income
from apps.sales import register

from .models import CreditEntry, Customer

METHODS = [('cash', 'Efectivo'), ('card_debit', 'Débito'), ('card_credit', 'Crédito'), ('transfer', 'Transferencia')]


class CreditError(Exception):
    pass


def lock(customer):
    return Customer.objects.select_for_update().get(pk=customer.pk)


def balance(customer):
    total = CreditEntry.objects.filter(customer=customer).aggregate(total=Sum('amount'))['total']
    return total or Decimal('0.00')


def check_limit(customer, amount):
    if customer.credit_limit is None:
        return
    owed = balance(customer)
    if owed + amount > customer.credit_limit:
        room = max(Decimal('0'), customer.credit_limit - owed)
        raise CreditError(
            f'{customer.name} puede deber hasta ${customer.credit_limit:,.2f} '
            f'y ya debe ${owed:,.2f}: solo se le puede fiar ${room:,.2f} más.')


def charge(sale, user):
    CreditEntry.objects.create(
        organization=sale.organization, customer=sale.customer, sale=sale, branch=sale.branch,
        kind='charge', amount=sale.credit_amount, created_by=user)


def cancel_sale(sale, user):
    """Quita de la deuda lo que se fió en esa venta; lo ya abonado queda a su favor."""
    entries = CreditEntry.objects.filter(sale=sale)
    pending = entries.aggregate(total=Sum('amount'))['total'] or Decimal('0')
    if pending:
        CreditEntry.objects.create(
            organization=sale.organization, customer=entries.first().customer, sale=sale,
            branch=sale.branch, kind='cancel', amount=-pending, created_by=user)


def pay(customer, amount, method, branch, user):
    """Abono: baja la deuda, entra a la caja y queda como ingreso."""
    owed = balance(customer)
    if amount <= 0:
        raise CreditError('Escribe cuánto abona.')
    if amount > owed:
        raise CreditError(f'Solo debe ${owed:,.2f}.')
    organization = customer.organization
    CreditEntry.objects.create(
        organization=organization, customer=customer, branch=branch, kind='payment',
        amount=-amount, method=method, created_by=user)
    register.add_move(organization, branch, 'abono', method, amount, user, note=customer.name[:200])
    Income.objects.create(
        organization=organization, customer=customer, branch=branch, created_by=user,
        type='sale', amount=amount, description=f'Abono de fiado de {customer.name}',
        date=timezone.localdate(), reference='Abono')
