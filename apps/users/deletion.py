"""Eliminar cuenta: la de una persona, al momento; la de un negocio, a los 7 días."""
import logging
from datetime import timedelta

from auditlog.context import disable_auditlog
from auditlog.models import LogEntry
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Avg, Count
from django.utils import timezone

from apps.billing.models import PlanPayment, Subscription
from apps.sales.models import SaleItem
from core.mail_service import send_email

from .models import AccountDeletion, Membership, Organization, User, UserInvitation

GRACE_DAYS = 7
logger = logging.getLogger(__name__)


def removes_business(user):
    """El negocio entero se va solo si quien lo pide es su único administrador activo."""
    membership = Membership.objects.filter(user=user).first()
    if not membership or not membership.is_active or membership.role != 'admin_central':
        return False
    return not Membership.objects.filter(
        organization=membership.organization, role='admin_central', is_active=True, user__is_active=True,
    ).exclude(user=user).exists()


@transaction.atomic
def request_deletion(user, survey):
    membership = Membership.objects.select_related('organization').filter(user=user).first()
    org = membership.organization if membership else None
    business = removes_business(user)
    subscription = Subscription.objects.filter(organization=org).first() if org else None
    record = AccountDeletion(
        kind='business' if business else 'account',
        status='pending' if business else 'done',
        rating=survey.get('rating') or None,
        reason=survey.get('reason', ''),
        comment=survey.get('comment', ''),
        organization=org,
        organization_name=org.name if org else '',
        plan=subscription.plan if subscription else '',
        days_as_customer=(timezone.now() - (org.created_at if org else user.date_joined)).days,
    )
    if not business:
        record.save()
        _erase_users([user])
        return record

    members = User.objects.filter(membership__organization=org, is_active=True,
                                  is_staff=False, is_superuser=False)
    record.user_ids = list(members.values_list('pk', flat=True))
    record.contact_email = user.email
    record.purge_at = timezone.now() + timedelta(days=GRACE_DAYS)
    record.save()
    members.update(is_active=False)
    Organization.objects.filter(pk=org.pk).update(is_active=False)
    UserInvitation.objects.filter(organization=org, accepted=False).delete()
    return record


@transaction.atomic
def restore(record):
    """Soporte: deshace una baja de negocio que todavía no se borra."""
    if record.status != 'pending' or not record.organization_id:
        return False
    User.objects.filter(pk__in=record.user_ids).update(is_active=True)
    Organization.objects.filter(pk=record.organization_id).update(is_active=True)
    record.status, record.contact_email, record.purge_at = 'cancelled', '', None
    record.save(update_fields=['status', 'contact_email', 'purge_at'])
    return True


def _erase_users(users, history=False):
    """`history` borra también lo que hicieron; si no, solo el historial de sus propios datos."""
    files = [user.avatar for user in users if user.avatar]
    with disable_auditlog():
        ids = [user.pk for user in users]
        LogEntry.objects.filter(content_type=ContentType.objects.get_for_model(User),
                                object_id__in=ids).delete()
        if history:
            LogEntry.objects.filter(actor_id__in=ids).delete()
        User.objects.filter(pk__in=ids).delete()
    _delete_files(files)


def _delete_files(files):
    def remove():
        for file in files:
            try:
                file.delete(save=False)
            except OSError:
                logger.warning('No se pudo borrar el archivo %s', file.name)
    transaction.on_commit(remove)


@transaction.atomic
def purge(record):
    org = Organization.objects.filter(pk=record.organization_id).first()
    if org:
        record.payments = [{
            'amount': str(p.amount), 'plan': p.plan, 'period': p.period, 'status': p.status,
            'link_id': p.link_id, 'paid_at': p.paid_at.isoformat() if p.paid_at else None,
            'rfc': org.rfc, 'razon_social': org.razon_social,
        } for p in PlanPayment.objects.filter(organization=org, status__in=('paid', 'review'))]
        users = list(User.objects.filter(membership__organization=org, is_staff=False, is_superuser=False))
        files = [org.logo] if org.logo else []
        with disable_auditlog():
            # Las líneas de venta protegen su presentación: se van antes que el resto.
            SaleItem.objects.filter(organization=org).delete()
            org.delete()
        _erase_users(users, history=True)
        _delete_files(files)
    record.organization = None
    record.status, record.contact_email, record.user_ids = 'done', '', []
    record.save(update_fields=['organization', 'status', 'contact_email', 'user_ids', 'payments'])


def purge_due():
    """Borra los negocios cuyo plazo ya venció. Devuelve cuántos."""
    done = 0
    for record in AccountDeletion.objects.filter(status='pending', purge_at__lte=timezone.now()):
        try:
            purge(record)
            done += 1
        except Exception:
            logger.exception('No se pudo borrar la baja %s', record.pk)
    return done


def analytics():
    """Cifras de las bajas para la consola de soporte; las recuperadas no cuentan."""
    records = AccountDeletion.objects.exclude(status='cancelled')
    by_rating = dict(records.exclude(rating=None).values_list('rating').annotate(n=Count('pk')).order_by())
    by_reason = records.exclude(reason='').values_list('reason').annotate(n=Count('pk')).order_by('-n')
    names = dict(AccountDeletion.REASONS)
    average = records.aggregate(average=Avg('rating'))['average']
    return {
        'total': records.count(),
        'businesses': records.filter(kind='business').count(),
        'pending': records.filter(status='pending').count(),
        'average': round(average, 1) if average is not None else None,
        'ratings': [(n, by_rating.get(n, 0)) for n in range(5, 0, -1)],
        'reasons': [(names.get(reason, reason), n) for reason, n in by_reason],
        'comments': records.exclude(comment='')[:5],
    }
