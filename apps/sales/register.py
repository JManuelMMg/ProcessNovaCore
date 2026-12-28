"""La caja: cada entrada o salida de dinero y el corte que las cierra."""
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum

from apps.users.models import Branch

from .models import CashCut, CashMove, SalesPayment

ZERO = Decimal('0.00')


def add_move(organization, branch, kind, method, amount, user, *, sale=None, note=''):
    if branch and amount:
        CashMove.objects.create(
            organization=organization, branch=branch, kind=kind, method=method,
            amount=amount, created_by=user, sale=sale, note=note)


def record_sale(sale, collected):
    """Lo cobrado de una venta, sin el cambio. Sin pago anotado (pedidos) no toca la caja."""
    payment = sale.payments.first()
    if payment and collected > 0:
        add_move(sale.organization, sale.branch, 'sale', payment.method, collected,
                 sale.created_by, sale=sale)


def record_cancel(sale, user):
    """Devuelve lo que esa venta metió a la caja."""
    moves = dict(sale.cash_moves.values_list('method').annotate(total=Sum('amount')))
    if not sale.cash_moves.filter(kind='sale').exists():  # Venta anterior a la caja: se toma de su pago.
        payment = sale.payments.first()
        collected = sale.total - sale.credit_amount
        if payment and collected > 0:
            moves[payment.method] = moves.get(payment.method, ZERO) + collected
    for method, total in moves.items():
        add_move(sale.organization, sale.branch, 'cancel', method, -total, user,
                 sale=sale, note=f'Venta {sale.number}')


def pending(organization, branch):
    return CashMove.objects.for_org(organization).filter(branch=branch, cut=None)


def last_cut(organization, branch):
    return CashCut.objects.for_org(organization).filter(branch=branch).first()


def summary(moves, opening):
    """Totales de una lista de movimientos, y el efectivo que debe haber en el cajón."""
    labels = dict(SalesPayment.PAYMENT_METHODS)
    methods, kinds = {}, {}
    for move in moves:
        methods[move.method] = methods.get(move.method, ZERO) + move.amount
        if move.method == 'cash':
            kinds[move.kind] = kinds.get(move.kind, ZERO) + move.amount
    cash = methods.get('cash', ZERO)
    return {
        'opening': opening,
        'cash_rows': [(label, kinds[kind]) for kind, label in CashMove.KINDS if kind in kinds],
        'other_rows': [(labels.get(method, method), total)
                       for method, total in methods.items() if method != 'cash'],
        'expected': opening + cash,
    }


def close_cut(organization, branch, user, *, opening, counted, left, notes=''):
    with transaction.atomic():
        # Bloquear la sucursal impide que dos cortes a la vez cuenten lo mismo.
        Branch.objects.select_for_update(no_key=True).get(pk=branch.pk)
        moves = list(pending(organization, branch).select_for_update())
        expected = summary(moves, opening)['expected']
        cut = CashCut.objects.create(
            organization=organization, branch=branch, created_by=user, opening=opening,
            expected=expected, counted=counted, difference=counted - expected,
            left=left, notes=notes)
        CashMove.objects.filter(pk__in=[move.pk for move in moves]).update(cut=cut)
    return cut
