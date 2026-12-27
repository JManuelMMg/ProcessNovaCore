from django.contrib import admin
from unfold.admin import ModelAdmin

from . import services
from .models import STATUS_LABELS, Subscription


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
