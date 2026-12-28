from functools import wraps
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.contrib import messages

ROLE_ADMIN = 'admin_central'
ROLE_BRANCH_MANAGER = 'branch_manager'
ROLE_EMPLOYEE = 'employee'

ROLE_LABELS = {
    ROLE_ADMIN: 'Administrador Central',
    ROLE_BRANCH_MANAGER: 'Encargado de Sucursal',
    ROLE_EMPLOYEE: 'Empleado',
}

MODULE_PERMISSIONS = {
    'dashboard': [ROLE_ADMIN, ROLE_BRANCH_MANAGER, ROLE_EMPLOYEE],
    'pos': [ROLE_ADMIN, ROLE_BRANCH_MANAGER, ROLE_EMPLOYEE],
    'inventory_view': [ROLE_ADMIN, ROLE_BRANCH_MANAGER, ROLE_EMPLOYEE],
    'inventory_create': [ROLE_ADMIN, ROLE_BRANCH_MANAGER, ROLE_EMPLOYEE],
    'inventory_edit': [ROLE_ADMIN, ROLE_BRANCH_MANAGER],
    'sales_history': [ROLE_ADMIN, ROLE_BRANCH_MANAGER],
    'crm': [ROLE_ADMIN, ROLE_BRANCH_MANAGER, ROLE_EMPLOYEE],
    # Lo fiado en la caja se cobra en todos los planes, aunque no traigan Clientes.
    'credit': [ROLE_ADMIN, ROLE_BRANCH_MANAGER, ROLE_EMPLOYEE],
    # Cuánto compra cada cliente, y eliminar clientes: el empleado de caja no.
    'crm_amounts': [ROLE_ADMIN, ROLE_BRANCH_MANAGER],
    'crm_delete': [ROLE_ADMIN, ROLE_BRANCH_MANAGER],
    'finance': [ROLE_ADMIN, ROLE_BRANCH_MANAGER],
    'purchases': [ROLE_ADMIN, ROLE_BRANCH_MANAGER],
    'hr': [ROLE_ADMIN],
    'hr_view': [ROLE_ADMIN, ROLE_BRANCH_MANAGER],
    'hr_create': [ROLE_ADMIN, ROLE_BRANCH_MANAGER],
    'hr_edit': [ROLE_ADMIN, ROLE_BRANCH_MANAGER],
    'logistics': [ROLE_ADMIN, ROLE_BRANCH_MANAGER, ROLE_EMPLOYEE],
    'ai': [ROLE_ADMIN, ROLE_BRANCH_MANAGER, ROLE_EMPLOYEE],
    'users_manage': [ROLE_ADMIN],
    'branches_manage': [ROLE_ADMIN],
    'subscription_cancel': [ROLE_ADMIN],
    # «Correo» lee y envía desde el único buzón del servidor, el mismo para todas las
    # empresas: ningún rol de empresa lo usa. Solo el superusuario de la plataforma.
    'email': [],
}

# Permisos que además dependen del plan contratado (`apps.billing.plans.FEATURES`).
MODULE_FEATURES = {
    'purchases': 'purchases',
    'crm': 'customers', 'crm_amounts': 'customers', 'crm_delete': 'customers',
    'finance': 'finance',
    'ai': 'ai',
    'logistics': 'logistics',
    'hr': 'hr', 'hr_view': 'hr', 'hr_create': 'hr', 'hr_edit': 'hr',
}


def plan_has(user, feature):
    """Si el plan del negocio trae la función. Sin suscripción registrada no hay límites."""
    if user.is_superuser:
        return True
    if not hasattr(user, '_subscription'):
        # Se guarda en el usuario de la petición: el menú pregunta por muchos módulos.
        from apps.billing.models import Subscription
        user._subscription = Subscription.objects.filter(
            organization__memberships__user=user).first()
    return user._subscription is None or user._subscription.has_feature(feature)


def get_user_role(user):
    if user.is_superuser:
        return ROLE_ADMIN
    membership = getattr(user, 'membership', None)
    if membership and membership.is_active:
        return membership.role
    return ROLE_EMPLOYEE


def has_permission(user, module):
    if user.is_superuser:
        return True
    membership = getattr(user, 'membership', None)
    if membership and not membership.is_active:
        return False
    role = get_user_role(user)
    if role not in MODULE_PERMISSIONS.get(module, []):
        return False
    return module not in MODULE_FEATURES or plan_has(user, MODULE_FEATURES[module])


def role_required(*allowed_roles):
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect('login')
            role = get_user_role(request.user)
            if request.user.is_superuser or role in allowed_roles:
                return view_func(request, *args, **kwargs)
            messages.error(request, 'No tienes permiso para acceder a esta sección.')
            return redirect('dashboard')
        return wrapper
    return decorator


def permission_required(module):
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect('login')
            if not has_permission(request.user, module):
                messages.error(request, 'No tienes permiso para acceder a esta sección.')
                return redirect('dashboard')
            return view_func(request, *args, **kwargs)
        return wrapper
    return decorator


def tenant_required(view_func):
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('login')
        if not request.organization:
            messages.error(request, 'Tu cuenta no está vinculada a una organización.')
            return redirect('dashboard')
        return view_func(request, *args, **kwargs)
    return wrapper
