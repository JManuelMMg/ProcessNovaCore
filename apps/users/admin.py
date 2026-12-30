from django.contrib import admin
from unfold.admin import ModelAdmin
from django.contrib.auth.admin import GroupAdmin as BaseGroupAdmin, UserAdmin as BaseUserAdmin
from django.contrib.auth.models import Group
from auditlog.admin import LogEntryAdmin as BaseLogEntryAdmin
from auditlog.models import LogEntry as ChangeLog
from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm
from django.db import transaction
from apps.billing.services import start_trial
from core import admin_spanish

from .models import (
    Organization, Branch, Role, User, Membership, UserInvitation,
    AccountDeletion, AuditLog, Session
)
from . import deletion


@admin.register(AccountDeletion)
class AccountDeletionAdmin(ModelAdmin):
    list_display = ('organization_name', 'kind', 'status', 'rating', 'reason', 'comment',
                    'plan', 'days_as_customer', 'requested_at', 'purge_at')
    list_filter = ('status', 'kind', 'rating', 'reason', 'plan')
    search_fields = ('organization_name', 'comment', 'contact_email')
    actions = ['restore_businesses']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description='Recuperar el negocio (antes de que se borre)', permissions=['restore'])
    def restore_businesses(self, request, queryset):
        done = sum(deletion.restore(record) for record in queryset)
        self.message_user(request, f'Negocios recuperados: {done}')

    def has_restore_permission(self, request):
        return request.user.is_superuser


@admin.register(Organization)
class OrganizationAdmin(ModelAdmin):
    list_display = ('name', 'rfc', 'razon_social', 'city', 'state', 'is_active', 'created_at')
    search_fields = ('name', 'rfc', 'razon_social', 'email')

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not change:
            start_trial(obj)

    def delete_queryset(self, request, queryset):
        """Optimizamos la eliminación de organizaciones para evitar timeouts"""
        from django.contrib.admin.models import LogEntry
        from django.contrib.contenttypes.models import ContentType
        from auditlog.context import disable_auditlog

        with disable_auditlog():
            for org in queryset:
                with transaction.atomic():
                    # Eliminamos registros de log primero para reducir memoria
                    ContentType.objects.get_for_model(Organization)
                    LogEntry.objects.filter(
                        content_type_id=ContentType.objects.get_for_model(Organization).id,
                        object_id=org.id
                    ).delete()
                    # Eliminamos la organización
                    org.delete()


@admin.register(Branch)
class BranchAdmin(ModelAdmin):
    list_display = ('name', 'city', 'state', 'organization', 'is_main', 'is_active', 'manager')
    list_filter = ('organization', 'is_active', 'is_main')
    search_fields = ('name', 'city', 'state')


@admin.register(Role)
class RoleAdmin(ModelAdmin):
    list_display = ('name', 'is_system', 'is_active', 'organization')
    list_filter = ('organization', 'is_system', 'is_active')
    search_fields = ('name', 'description')


@admin.register(User)
class UserAdmin(BaseUserAdmin, ModelAdmin):
    form = UserChangeForm
    add_form = UserCreationForm
    change_password_form = AdminPasswordChangeForm
    list_display = (
        'username', 'email', 'first_name', 'last_name', 'phone', 
        'two_factor_enabled', 'is_staff', 'is_active'
    )
    fieldsets = BaseUserAdmin.fieldsets + (
        ('Información Adicional', {
            'fields': (
                'phone', 'mobile', 'avatar', 'bio', 'language', 'timezone',
                'two_factor_enabled', 'two_factor_secret', 'last_login_ip', 
                'last_login_agent', 'email_verified_at'
            )
        }),
    )
    list_filter = ('is_staff', 'is_superuser', 'is_active', 'language')
    search_fields = ('username', 'first_name', 'last_name', 'email', 'phone')


@admin.register(Membership)
class MembershipAdmin(ModelAdmin):
    list_display = ('user', 'organization', 'branch', 'role', 'custom_role', 'is_active', 'joined_at')
    list_filter = ('role', 'organization', 'is_active')
    search_fields = ('user__username', 'user__email', 'organization__name')


@admin.register(UserInvitation)
class UserInvitationAdmin(ModelAdmin):
    list_display = ('email', 'first_name', 'last_name', 'organization', 'role', 'accepted', 'expires_at', 'created_at')
    list_filter = ('organization', 'role', 'accepted')
    search_fields = ('email', 'first_name', 'last_name')


@admin.register(AuditLog)
class AuditLogAdmin(ModelAdmin):
    list_display = ('user', 'action', 'model_name', 'object_repr', 'ip_address', 'created_at', 'organization')
    list_filter = ('organization', 'action', 'model_name', 'created_at')
    search_fields = ('user__username', 'model_name', 'object_repr', 'notes')
    readonly_fields = ('created_at',)


@admin.register(Session)
class SessionAdmin(ModelAdmin):
    list_display = ('user', 'ip_address', 'location', 'is_active', 'created_at', 'last_activity_at', 'organization')
    list_filter = ('organization', 'is_active', 'created_at')
    search_fields = ('user__username', 'ip_address', 'location')


# Los que vienen de otras librerías se vuelven a registrar para que se vean igual.
admin.site.unregister(Group)
admin.site.unregister(ChangeLog)


@admin.register(Group)
class GroupAdmin(BaseGroupAdmin, ModelAdmin):
    pass


@admin.register(ChangeLog)
class ChangeLogAdmin(BaseLogEntryAdmin, ModelAdmin):
    pass

    # auditlog escribe estas columnas en inglés sin pasar por las traducciones.
    @admin.display(description='Cambios')
    def msg_short(self, obj):
        if obj.action in (ChangeLog.Action.DELETE, ChangeLog.Action.ACCESS):
            return ''
        # Solo campos propios: las relaciones inversas salen como «sales_set» y no dicen nada.
        model = obj.content_type.model_class()
        own = [*model._meta.fields, *model._meta.many_to_many] if model else []
        names = [str(f.verbose_name) for f in own if f.name in obj.changes_dict and not f.primary_key]
        fields = ', '.join(names)
        if len(fields) > 75:
            fields = fields[:fields.rfind(' ', 0, 75)] + ' …'
        return f'{len(names)} cambio{"" if len(names) == 1 else "s"}: {fields}'

    @admin.display(description='Usuario')
    def user_url(self, obj):
        return super().user_url(obj) if obj.actor else 'Sistema'

    @admin.display(description='Folio de operación')
    def cid_url(self, obj):
        return super().cid_url(obj)
