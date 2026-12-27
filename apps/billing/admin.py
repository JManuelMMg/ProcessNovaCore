from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import PlanPayment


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
