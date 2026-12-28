from calendar import monthrange
from datetime import timedelta

from auditlog.registry import auditlog
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from apps.users.models import Organization
from core.models import TenantAwareModel

from . import plans

TRIAL, ACTIVE, GRACE, READONLY = 'trial', 'active', 'grace', 'readonly'
STATUS_LABELS = {TRIAL: 'En prueba', ACTIVE: 'Activa', GRACE: 'Pago pendiente', READONLY: 'Solo lectura'}


def add_months(day, months):
    """El mismo día, `months` meses después; 31 de enero + 1 da el último de febrero."""
    year, month = divmod(day.month - 1 + months, 12)
    year, month = day.year + year, month + 1
    return day.replace(year=year, month=month, day=min(day.day, monthrange(year, month)[1]))


class Subscription(models.Model):
    MONTHLY, YEARLY = 'monthly', 'yearly'
    PERIODS = [(MONTHLY, 'Mensual'), (YEARLY, 'Anual')]

    organization = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name='subscription',
                                        verbose_name='negocio')
    plan = models.CharField('plan', max_length=20, choices=[(p.key, p.name) for p in plans.PLANS.values()])
    period = models.CharField('periodo', max_length=10, choices=PERIODS, default=MONTHLY)
    trial_ends = models.DateField('prueba hasta', null=True, blank=True)
    paid_until = models.DateField('pagado hasta', null=True, blank=True)
    extra_branches = models.PositiveSmallIntegerField('sucursales extra', default=0)
    founder_since = models.DateField('fundador desde', null=True, blank=True)
    founder_lost = models.BooleanField('perdió el precio de fundador', default=False)
    cancelled_at = models.DateField('cancelada el', null=True, blank=True)
    ai_month = models.CharField(max_length=7, blank=True, editable=False)
    ai_used = models.PositiveIntegerField('preguntas de IA del mes', default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'suscripción'
        verbose_name_plural = 'suscripciones'

    def __str__(self):
        return f'{self.organization.name} — {self.plan_info.name}'

    def clean(self):
        if self.founder_since:
            others = Subscription.objects.filter(founder_since__isnull=False).exclude(pk=self.pk)
            if others.count() >= plans.FOUNDER_SPOTS:
                raise ValidationError({'founder_since': f'Ya se ocuparon los {plans.FOUNDER_SPOTS} lugares de fundador.'})

    @property
    def plan_info(self):
        return plans.PLANS[self.plan]

    def covered_until(self):
        """Último día cubierto, pagado o de prueba."""
        return max(filter(None, (self.paid_until, self.trial_ends)), default=None)

    def cutoff(self):
        """Último día en que se puede vender: lo pagado lleva días de gracia, salvo cancelación."""
        end = self.covered_until()
        if end and end == self.paid_until and not self.cancelled_at:
            return end + timedelta(days=plans.GRACE_DAYS)
        return end

    def status(self, today=None):
        today = today or timezone.localdate()
        if self.plan == plans.FREE:
            return ACTIVE
        if self.paid_until and today <= self.paid_until:
            return ACTIVE
        if self.trial_ends and today <= self.trial_ends:
            return TRIAL
        cutoff = self.cutoff()
        return GRACE if cutoff and today <= cutoff else READONLY

    def is_founder(self, today=None):
        today = today or timezone.localdate()
        lost = self.founder_lost or self.cancelled_at
        return bool(self.founder_since) and not lost and today < add_months(self.founder_since, plans.FOUNDER_MONTHS)

    def extras_for(self, plan_key):
        return self.extra_branches if plan_key == plans.EXTRA_BRANCH_PLAN else 0

    def monthly_price(self):
        plan = self.plan_info
        base = plan.founder if self.is_founder() else plan.monthly
        return base + self.extras_for(self.plan) * plans.EXTRA_BRANCH_PRICE

    def price(self):
        """Lo que se cobra por periodo."""
        months = plans.ANNUAL_MONTHS if self.period == self.YEARLY else 1
        return self.monthly_price() * months

    def has_feature(self, feature):
        return feature in self.plan_info.features

    def user_limit(self):
        return self.plan_info.users

    def branch_limit(self):
        if self.status() == TRIAL:
            return plans.TRIAL_BRANCHES
        return self.plan_info.branches + self.extras_for(self.plan)


class PlanPayment(TenantAwareModel):
    """Un pago en línea de un mes o un año. Solo queda `paid` cuando pey lo confirma."""

    STATUS_CHOICES = [
        ('pending', 'Pendiente'),
        ('paid', 'Pagado'),
        ('review', 'Por revisar'),
    ]

    plan = models.CharField('plan', max_length=20)
    period = models.CharField('periodo', max_length=10, choices=Subscription.PERIODS, default=Subscription.MONTHLY)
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
        if self.plan in plans.PLANS:
            return plans.PLANS[self.plan].name
        return plans.LEGACY_PLANS.get(self.plan, 'Cobro de prueba')


auditlog.register(PlanPayment)
