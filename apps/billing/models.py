from calendar import monthrange
from datetime import date

from auditlog.registry import auditlog
from django.conf import settings
from django.db import models
from django.db.models import Max

from core.models import TenantAwareModel

from .plans import PLANS


class PlanPayment(TenantAwareModel):
    """El pago de un mes de plan. Solo queda `paid` cuando pey lo confirma."""

    STATUS_CHOICES = [
        ('pending', 'Pendiente'),
        ('paid', 'Pagado'),
        ('review', 'Por revisar'),
    ]

    plan = models.CharField('plan', max_length=20)
    amount = models.DecimalField('monto', max_digits=10, decimal_places=2)
    status = models.CharField('estado', max_length=10, choices=STATUS_CHOICES, default='pending')
    link_id = models.CharField(max_length=40, unique=True, null=True, blank=True)
    link_url = models.URLField(max_length=500, blank=True)
    period_start = models.DateField('desde', null=True, blank=True)
    period_end = models.DateField('hasta', null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                   blank=True, related_name='+')
    created_at = models.DateTimeField('creado', auto_now_add=True)
    paid_at = models.DateTimeField('pagado el', null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Pago de plan'
        verbose_name_plural = 'Pagos de planes'

    def __str__(self):
        return f'{self.organization} - {self.plan_label} ${self.amount}'

    @property
    def plan_label(self):
        return PLANS[self.plan][0] if self.plan in PLANS else 'Cobro de prueba'


def add_month(day: date) -> date:
    year, month = day.year + day.month // 12, day.month % 12 + 1
    return date(year, month, min(day.day, monthrange(year, month)[1]))


def paid_until(organization) -> date | None:
    paid = PlanPayment.objects.for_org(organization).filter(status='paid')
    return paid.aggregate(end=Max('period_end'))['end']


auditlog.register(PlanPayment)
