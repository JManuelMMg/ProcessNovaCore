from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib.auth import login
from django.contrib import messages
from django.db import transaction
from django.core.exceptions import ValidationError
from django.core.validators import validate_ipv46_address
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
import logging
from datetime import timedelta

logger = logging.getLogger(__name__)

from apps.billing import services as billing
from apps.billing.models import Subscription
from apps.inventory.profiles import apply_profiles
from core.antispam import client_ip
from core.permissions import permission_required, tenant_required
from .models import AuditLog, Membership, Organization, Branch, User, UserInvitation
from .forms import (UserInviteForm, BranchForm, BusinessTypesForm, EmailInviteForm, AcceptInviteForm,
                    FiscalDataForm)
from .emails import TEAM_EMAIL, send_cancellation_notice, send_user_invitation
from apps.sales.sample import sample_sale
from .ticket import TicketDesignForm, ticket_config


@login_required
@tenant_required
@permission_required('users_manage')
def user_list(request):
    memberships = Membership.objects.filter(
        organization=request.organization
    ).select_related('user', 'branch')
    pending_invites = UserInvitation.objects.filter(
        organization=request.organization, accepted=False
    )
    return render(request, 'users/user_list.html', {
        'memberships': memberships,
        'pending_invites': pending_invites,
    })


@login_required
@tenant_required
@permission_required('users_manage')
def user_create(request):
    if not billing.can_add_user(request.organization):
        messages.error(request, billing.limit_message(request.organization, 'usuarios'))
        return redirect('users:user_list')
    if request.method == 'POST':
        form = UserInviteForm(request.POST, organization=request.organization)
        if form.is_valid():
            user = form.save()
            Membership.objects.create(
                user=user,
                organization=request.organization,
                role=form.cleaned_data['role'],
                branch=form.cleaned_data.get('branch'),
            )
            messages.success(request, f'Usuario "{user.username}" creado correctamente.')
            return redirect('users:user_list')
    else:
        form = UserInviteForm(organization=request.organization)
    return render(request, 'users/user_form.html', {'form': form})


@login_required
@tenant_required
@permission_required('users_manage')
def user_invite(request):
    if not billing.can_add_user(request.organization):
        messages.error(request, billing.limit_message(request.organization, 'usuarios'))
        return redirect('users:user_list')
    if request.method == 'POST':
        form = EmailInviteForm(request.POST, organization=request.organization)
        if form.is_valid():
            invitation = form.save(commit=False)
            invitation.organization = request.organization
            invitation.invited_by = request.user
            invitation.save()
            try:
                send_user_invitation(invitation, request)
                messages.success(request, f'Invitación enviada a {invitation.email}')
            except Exception as e:
                messages.warning(
                    request,
                    f'Invitación creada pero el correo no se pudo enviar: {e}. '
                    f'Comparte este enlace: /users/invite/accept/{invitation.token}/'
                )
            return redirect('users:user_list')
    else:
        form = EmailInviteForm(organization=request.organization)
    return render(request, 'users/invite_form.html', {'form': form})


@transaction.atomic
def accept_invite(request, token):
    invitation = get_object_or_404(UserInvitation, token=token)
    if not invitation.is_valid:
        return render(request, 'users/invite_expired.html', {'invitation': invitation})
    # La invitación ya ocupaba su lugar; aquí se cuentan solo los miembros.
    if not billing.can_add_user(invitation.organization, invitations=False):
        messages.error(request, 'El equipo de este negocio ya está completo. Pide a quien te invitó que revise su plan.')
        return redirect('login')

    if request.method == 'POST':
        form = AcceptInviteForm(request.POST)
        if form.is_valid():
            user = form.save(commit=False)
            user.email = invitation.email
            user.first_name = invitation.first_name
            user.last_name = invitation.last_name
            user.save()
            Membership.objects.create(
                user=user,
                organization=invitation.organization,
                role=invitation.role,
                branch=invitation.branch,
            )
            invitation.accepted = True
            invitation.accepted_at = timezone.now()  # Bug 4 fix: registrar fecha de aceptación
            invitation.save()
            login(request, user)
            messages.success(request, f'¡Bienvenido a {invitation.organization.name}!')
            return redirect('dashboard')
    else:
        form = AcceptInviteForm(initial={'username': invitation.email.split('@')[0]})

    return render(request, 'users/accept_invite.html', {
        'form': form,
        'invitation': invitation,
    })


def _added_message(categories) -> str:
    if not categories:
        return 'No hubo categorías nuevas.'
    names = ', '.join(category.name for category in categories)
    if len(categories) == 1:
        return f'Se agregó 1 categoría: {names}.'
    return f'Se agregaron {len(categories)} categorías: {names}.'


@login_required
@tenant_required
@permission_required('users_manage')
def business_types_edit(request):
    """Cambiar los giros del negocio. Agregar crea categorías; quitar no borra nada."""
    organization = request.organization
    if request.method == 'POST':
        form = BusinessTypesForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                organization.business_types = form.cleaned_data['business_types']
                organization.save(update_fields=['business_types', 'updated_at'])
                created = apply_profiles(organization, organization.business_types)
            messages.success(request, f'Giros guardados. {_added_message(created)}')
            return redirect('users:business_types')
    else:
        form = BusinessTypesForm(initial={'business_types': organization.business_types})
    return render(request, 'users/business_types.html', {'form': form})


@login_required
@tenant_required
@permission_required('users_manage')
def fiscal_data(request):
    """RFC y razón social, para quien no los dio al registrarse."""
    # Copia recién leída: un formulario inválido no debe ensuciar la de la petición.
    organization = Organization.objects.get(pk=request.organization.pk)
    form = FiscalDataForm(request.POST or None, instance=organization)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Datos fiscales guardados.')
        return redirect('users:fiscal_data')
    return render(request, 'users/fiscal_data.html', {'form': form})


@login_required
@tenant_required
@permission_required('users_manage')
def ticket_design(request):
    organization = request.organization
    current = ticket_config(organization)
    if request.method == 'POST':
        form = TicketDesignForm(request.POST, request.FILES)
        if form.is_valid():
            organization.ticket_settings = form.settings(current)
            organization.save(update_fields=['ticket_settings', 'updated_at'])
            messages.success(request, 'Diseño del ticket guardado.')
            return redirect('users:ticket_design')
    else:
        form = TicketDesignForm(initial=current)
    return render(request, 'users/ticket_design.html', {
        'form': form, 'cfg': current, 'preview': True, 'organization': organization,
        **sample_sale(request),
    })


@login_required
@tenant_required
@permission_required('branches_manage')
def branch_list(request):
    branches = Branch.objects.for_org(request.organization)
    return render(request, 'users/branch_list.html', {'branches': branches})


@login_required
@tenant_required
@permission_required('branches_manage')
def branch_create(request):
    if not billing.can_add_branch(request.organization):
        messages.error(request, billing.limit_message(request.organization, 'sucursales'))
        return redirect('users:branch_list')
    if request.method == 'POST':
        form = BranchForm(request.POST)
        if form.is_valid():
            branch = form.save(commit=False)
            branch.organization = request.organization
            if branch.is_main:
                Branch.objects.filter(
                    organization=request.organization, is_main=True
                ).update(is_main=False)
            branch.save()
            messages.success(request, f'Sucursal "{branch.name}" creada.')
            return redirect('users:branch_list')
    else:
        form = BranchForm()
    return render(request, 'users/branch_form.html', {'form': form})


@login_required
@tenant_required
@permission_required('branches_manage')
def branch_switch(request):
    if request.method == 'POST':
        branch_id = request.POST.get('branch_id')
        branch = get_object_or_404(
            Branch.objects.for_org(request.organization),
            id=branch_id,
        )
        request.session['active_branch_id'] = branch.id
        request.session.pop('current_sale', None)
        messages.success(request, f'Sucursal activa: {branch.name}')
    referer = request.META.get('HTTP_REFERER', '')
    if url_has_allowed_host_and_scheme(
        referer, allowed_hosts={request.get_host()}, require_https=request.is_secure(),
    ):
        return redirect(referer)
    return redirect('dashboard')


@login_required
@tenant_required
@permission_required('users_manage')
def user_edit(request, user_id):
    """Editar rol y sucursal de un miembro del equipo."""
    membership = get_object_or_404(
        Membership.objects.select_related('user', 'branch'),
        user_id=user_id,
        organization=request.organization,
    )
    if request.method == 'POST':
        new_role = request.POST.get('role')
        new_branch_id = request.POST.get('branch')
        valid_roles = [r[0] for r in Membership.ROLE_CHOICES]
        if new_role not in valid_roles:
            messages.error(request, 'Rol inválido.')
            return redirect('users:user_list')
        membership.role = new_role
        if new_branch_id:
            branch = Branch.objects.for_org(request.organization).filter(id=new_branch_id).first()
            membership.branch = branch
        else:
            membership.branch = None
        membership.save()
        messages.success(request, f'Usuario "{membership.user.username}" actualizado.')
        return redirect('users:user_list')

    branches = Branch.objects.for_org(request.organization).filter(is_active=True)
    return render(request, 'users/user_edit.html', {
        'membership': membership,
        'branches': branches,
        'role_choices': Membership.ROLE_CHOICES,
    })


@login_required
@tenant_required
@permission_required('users_manage')
@require_POST
def user_deactivate(request, user_id):
    """Activar / desactivar un miembro del equipo."""
    membership = get_object_or_404(
        Membership, user_id=user_id, organization=request.organization
    )
    if membership.user == request.user:
        messages.error(request, 'No puedes desactivarte a ti mismo.')
        return redirect('users:user_list')
    if not membership.is_active and not billing.can_add_user(request.organization):
        messages.error(request, billing.limit_message(request.organization, 'usuarios'))
        return redirect('users:user_list')
    membership.is_active = not membership.is_active
    membership.save()
    estado = 'activado' if membership.is_active else 'desactivado'
    messages.success(request, f'Usuario "{membership.user.username}" {estado}.')
    return redirect('users:user_list')


@login_required
@tenant_required
@permission_required('users_manage')
@require_POST
def invitation_revoke(request, invitation_id):
    """Revocar una invitación pendiente."""
    invitation = get_object_or_404(
        UserInvitation, id=invitation_id, organization=request.organization, accepted=False
    )
    invitation.delete()
    messages.success(request, f'Invitación a {invitation.email} revocada.')
    return redirect('users:user_list')


@login_required
@tenant_required
@permission_required('branches_manage')
def branch_edit(request, branch_id):
    """Editar una sucursal existente."""
    branch = get_object_or_404(
        Branch.objects.for_org(request.organization), id=branch_id
    )
    if request.method == 'POST':
        form = BranchForm(request.POST, instance=branch)
        if form.is_valid():
            b = form.save(commit=False)
            if b.is_main:
                Branch.objects.filter(
                    organization=request.organization, is_main=True
                ).exclude(id=branch.id).update(is_main=False)
            b.save()
            messages.success(request, f'Sucursal "{b.name}" actualizada.')
            return redirect('users:branch_list')
    else:
        form = BranchForm(instance=branch)
    return render(request, 'users/branch_form.html', {'form': form, 'branch': branch})


@login_required
def user_profile(request):
    """Ver y editar el perfil del usuario autenticado."""
    from apps.users.models import User as UserModel
    user_obj = request.user
    if request.method == 'POST':
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        email = request.POST.get('email', '').strip()
        phone = request.POST.get('phone', '').strip()
        user_obj.first_name = first_name
        user_obj.last_name = last_name
        user_obj.email = email
        user_obj.phone = phone
        user_obj.save()
        messages.success(request, 'Perfil actualizado correctamente.')
        return redirect('user_profile')
    return render(request, 'users/user_profile.html', {'profile_user': user_obj})


CANCELLATION = 'Cancelación de suscripción'


def _recent_cancellation(organization):
    # Vale un día: evita avisos repetidos sin dejar sin botón a quien vuelva a contratar.
    return AuditLog.objects.filter(
        organization=organization, model_name=CANCELLATION,
        created_at__gte=timezone.now() - timedelta(days=1),
    ).first()


def _record_cancellation(request):
    """Deja constancia y devuelve el registro nuevo, o None si ya había uno."""
    ip = client_ip(None, request)
    try:
        validate_ipv46_address(ip)
    except ValidationError:
        ip = None
    with transaction.atomic():
        # El candado sobre la organización evita dos registros por un doble clic.
        organization = Organization.objects.select_for_update().get(pk=request.organization.pk)
        # La cuenta cancelada no tiene días de gracia y pierde el precio de fundador.
        Subscription.objects.filter(organization=organization, cancelled_at__isnull=True).update(
            cancelled_at=timezone.localdate())
        if _recent_cancellation(organization):
            return None
        return AuditLog.objects.create(
            organization=organization, user=request.user, action='other', model_name=CANCELLATION,
            object_id=str(organization.pk), object_repr=organization.name[:255],
            changes={'aviso_enviado': False}, ip_address=ip,
            user_agent=request.META.get('HTTP_USER_AGENT', '')[:500],
            request_path=request.path, request_method=request.method,
        )


@login_required
@tenant_required
@permission_required('subscription_cancel')
def subscription(request):
    """Cancelación inmediata (LFPC, art. 76 BIS, fr. IX). No borra datos ni quita el acceso."""
    error = ''
    if request.method == 'POST':
        if request.POST.get('confirmar'):
            record = _record_cancellation(request)
            # El aviso va después de guardar: si el correo falla, la cancelación ya quedó.
            if record and send_cancellation_notice(record):
                record.changes = {'aviso_enviado': True}
                record.save(update_fields=['changes'])
            return redirect('users:subscription')
        error = 'Marca la casilla para confirmar la cancelación.'
    return render(request, 'users/subscription.html', {
        'cancellation': _recent_cancellation(request.organization),
        'error': error,
        'team_email': TEAM_EMAIL,
    })
