import logging
from django.core.mail import EmailMessage, send_mail
from django.conf import settings
from django.template.loader import render_to_string
from django.utils import timezone

logger = logging.getLogger(__name__)


def send_user_invitation(invitation, request):
    accept_url = request.build_absolute_uri(
        f'/users/invite/accept/{invitation.token}/'
    )
    role_label = dict(invitation._meta.get_field('role').choices).get(
        invitation.role, invitation.role
    )
    context = {
        'invitation': invitation,
        'organization': invitation.organization,
        'role_label': role_label,
        'branch': invitation.branch,
        'accept_url': accept_url,
        'expires_at': invitation.expires_at,
    }
    subject = f'Invitación a ProcessNova — {invitation.organization.name}'
    message = render_to_string('users/emails/invitation.txt', context)
    html_message = render_to_string('users/emails/invitation.html', context)

    try:
        send_mail(
            subject=subject,
            message=message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[invitation.email],
            html_message=html_message,
            fail_silently=True,
        )
        logger.info('Email de invitación enviado a %s', invitation.email)
    except Exception as e:
        logger.exception('Error al enviar email de invitación a %s', invitation.email)
        # No fallamos, la aplicación continúa funcionando


# Buzón público del equipo, el mismo que dan los Términos.
TEAM_EMAIL = 'contactoisfaj@gmail.com'


def send_cancellation_notice(record):
    """Avisa al equipo de una cancelación. Devuelve False si el correo no salió."""
    organization, user = record.organization, record.user
    body = '\n'.join([
        'Un administrador canceló la suscripción desde el sistema.',
        'No generar nuevos cargos a partir de este aviso.',
        '',
        f'Folio: {record.pk}',
        f'Fecha: {timezone.localtime(record.created_at):%d/%m/%Y %H:%M %Z}',
        f'Negocio: {organization.name} ({organization.razon_social or "sin razón social"})',
        f'RFC: {organization.rfc or "sin registrar"}',
        f'Solicitó: {user.get_full_name() or user.get_username()} <{user.email}>',
    ])
    message = EmailMessage(
        subject=f'Cancelación de suscripción — {organization.name}',
        body=body, to=[TEAM_EMAIL], reply_to=[user.email] if user.email else None,
    )
    try:
        # El backend de respaldo no lanza el error: devuelve 0.
        return message.send() > 0
    except Exception:
        logger.exception('No se pudo avisar la cancelación con folio %s', record.pk)
        return False
