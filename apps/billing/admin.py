from django.contrib import admin
from unfold.admin import ModelAdmin

from . import services
from .models import STATUS_LABELS, PlanPayment, Subscription


@admin.register(PlanPayment)
class PlanPaymentAdmin(ModelAdmin):
    """Solo lectura: un pago lo marca pey, no una persona."""

    list_display = ('organization', 'plan', 'amount', 'status', 'period_end', 'created_at')
    list_filter = ('status', 'plan')
    search_fields = ('organization__name', 'link_id')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        # La consola pregunta por cada pago al borrar un negocio: solo se conserva el dinero recibido.
        return obj is not None and obj.status == 'pending'


@admin.register(Subscription)
class SubscriptionAdmin(ModelAdmin):
    list_display = ('organization', 'plan', 'status_label', 'period', 'amount', 'trial_ends', 'paid_until')
    list_filter = ('plan', 'period')
    search_fields = ('organization__name', 'organization__rfc')
    autocomplete_fields = ('organization',)
    actions = ('pay_month', 'pay_year')

    @admin.display(description='estado')
    def status_label(self, obj):
        return STATUS_LABELS[obj.status()]

    @admin.display(description='cobro por periodo')
    def amount(self, obj):
        return f'${obj.price():,}'

    def _pay(self, request, queryset, period, label):
        for subscription in queryset:
            services.register_payment(subscription, period)
        self.message_user(request, f'Pago {label} registrado en {len(queryset)} negocio(s).')

    @admin.action(description='Registrar pago mensual')
    def pay_month(self, request, queryset):
        self._pay(request, queryset, Subscription.MONTHLY, 'mensual')

    @admin.action(description='Registrar pago anual')
    def pay_year(self, request, queryset):
        self._pay(request, queryset, Subscription.YEARLY, 'anual')
