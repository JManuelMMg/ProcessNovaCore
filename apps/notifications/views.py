from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages

from django.core.paginator import Paginator
from django.db.models import Q

from apps.inventory.models import Stock
from apps.sales.models import Sale
from core.permissions import has_permission, permission_required, tenant_required
from core.mail_service import send_email, fetch_inbox, is_email_configured
from .forms import ComposeEmailForm
from .models import Notification


@login_required
@tenant_required
def notification_list(request):
    # Con el mismo instante de creación, el id decide: así una página no repite ni salta avisos.
    notices = _visible_notifications(request).order_by('-created_at', '-pk')
    page = Paginator(notices, 30).get_page(request.GET.get('page'))
    return render(request, 'notifications/notification_list.html', {'page_obj': page, 'notifications': page})


def _visible_notifications(request):
    """Los avisos de la empresa que esta persona puede ver, del más nuevo al más viejo.

    El administrador central ve todos los de la empresa. El resto ve los dirigidos a ella, los del
    sistema y, de su sucursal, las ventas (si puede ver el historial) y las existencias bajas.
    Clientes, permisos y envíos quedan para el administrador: estos avisos no traen sucursal.
    """
    own = Notification.objects.for_org(request.organization).filter(channel='in_app')
    if request.user_role == 'admin_central':
        return own.filter(Q(user=request.user) | Q(user__isnull=True))
    allowed = Q(user=request.user) | Q(user__isnull=True, type='system')
    if request.branch:
        branch_stock = Stock.objects.for_org(request.organization).filter(branch=request.branch).values('pk')
        allowed |= Q(user__isnull=True, type='stock_alert', related_id__in=branch_stock)
        if has_permission(request.user, 'sales_history'):
            branch_sales = Sale.objects.for_org(request.organization).filter(branch=request.branch).values('pk')
            allowed |= Q(user__isnull=True, type='sale', related_id__in=branch_sales)
    return own.filter(allowed)


@login_required
@tenant_required
@permission_required('email')
def inbox(request):
    emails = []
    error = None
    if is_email_configured():
        try:
            emails = fetch_inbox(limit=30)
        except Exception as e:
            error = str(e)
    else:
        error = 'Configura EMAIL_HOST_USER y EMAIL_HOST_PASSWORD en tu archivo .env'
    return render(request, 'notifications/inbox.html', {
        'emails': emails,
        'error': error,
        'configured': is_email_configured(),
    })


@login_required
@tenant_required
@permission_required('email')
def compose(request):
    if not is_email_configured():
        messages.error(request, 'Configura tu correo en .env antes de enviar.')
        return redirect('notifications:inbox')

    if request.method == 'POST':
        form = ComposeEmailForm(request.POST)
        if form.is_valid():
            try:
                send_email(
                    to=form.cleaned_data['to'],
                    subject=form.cleaned_data['subject'],
                    body=form.cleaned_data['body'],
                )
                messages.success(request, f'Correo enviado a {form.cleaned_data["to"]}')
                return redirect('notifications:inbox')
            except Exception as e:
                messages.error(request, f'Error al enviar: {e}')
    else:
        form = ComposeEmailForm()
    return render(request, 'notifications/compose.html', {'form': form})
