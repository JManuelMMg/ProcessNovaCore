from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Q, Sum
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_GET, require_POST
from django.utils import timezone
from datetime import timedelta

from core.permissions import permission_required, tenant_required
from apps.sales.models import Sale
from apps.users.models import Branch
from .models import Invoice, Income, Expense, Payment
from .forms import InvoiceFromSaleForm
from .scope import Period, active, limit
from . import cfdi as cfdi_service


def _invoices_qs(request):
    return Invoice.objects.for_org(request.organization).select_related('customer', 'sale')


# Lo que vino de la caja: ventas y sus cancelaciones.
FROM_SALES = Q(sale__isnull=False) | Q(type='sale')


def _total(queryset):
    return queryset.aggregate(Sum('amount'))['amount__sum'] or 0


def _by_branch(organization, incomes, expenses):
    entered = dict(incomes.order_by().values_list('branch_id').annotate(Sum('amount')))
    spent = dict(expenses.order_by().values_list('branch_id').annotate(Sum('amount')))
    rows = []
    for branch in [*Branch.objects.for_org(organization).order_by('-is_main', 'name'), None]:
        key = branch.pk if branch else None
        if key not in entered and key not in spent and not (branch and branch.is_active):
            continue
        came, went = entered.get(key, 0), spent.get(key, 0)
        rows.append({'name': branch.name if branch else 'Sin sucursal',
                     'entered': came, 'spent': went, 'left': came - went})
    return rows if len(rows) > 1 else []


@login_required
@tenant_required
@permission_required('finance')
def dashboard(request):
    """La cuenta del mes: cuánto entró, cuánto salió y cuánto quedó."""
    period = Period.from_request(request)
    incomes = active(period.movements(Income))
    expenses = active(period.movements(Expense))
    entered, sales, spent = _total(incomes), _total(incomes.filter(FROM_SALES)), _total(expenses)
    labels = dict(Expense.CATEGORY_CHOICES)
    categories = [
        (labels.get(code, code), total)
        for code, total in expenses.values_list('category')
        .annotate(total=Sum('amount')).order_by('-total')
    ]
    return render(request, 'finance/dashboard.html', {
        'period': period,
        'base_url': '',
        'sales': sales,
        'other': entered - sales,
        'entered': entered,
        'spent': spent,
        'left': entered - spent,
        'categories': categories,
        'by_branch': [] if period.one_branch else _by_branch(period.organization, incomes, expenses),
    })


@login_required
@tenant_required
@permission_required('finance')
def invoice_list(request):
    invoices = _invoices_qs(request)
    return render(request, 'finance/invoice_list.html', {'invoices': invoices})


@login_required
@tenant_required
@permission_required('finance')
def invoice_detail(request, pk):
    invoice = get_object_or_404(_invoices_qs(request), pk=pk)
    return render(request, 'finance/invoice_detail.html', {
        'invoice': invoice,
        'payments': invoice.payments.all(),
        'items': invoice.items.select_related('product').all(),
    })


@login_required
@tenant_required
@permission_required('finance')
@require_POST
def invoice_stamp(request, pk):
    invoice = get_object_or_404(_invoices_qs(request), pk=pk)
    if invoice.cfdi_status == 'stamped':
        messages.info(request, 'Esta factura ya está timbrada.')
        return redirect('finance:invoice_detail', pk=pk)
    try:
        result = cfdi_service.stamp_cfdi(invoice, request.organization)
        messages.success(request, f'CFDI timbrado. UUID: {result["uuid"]}')
    except ValueError as e:
        messages.error(request, str(e))
    return redirect('finance:invoice_detail', pk=pk)


@login_required
@tenant_required
@permission_required('finance')
def invoice_download_xml(request, pk):
    invoice = get_object_or_404(_invoices_qs(request), pk=pk)
    if not invoice.xml_content:
        messages.error(request, 'La factura no tiene XML generado.')
        return redirect('finance:invoice_detail', pk=pk)
    response = HttpResponse(invoice.xml_content, content_type='application/xml')
    response['Content-Disposition'] = f'attachment; filename="CFDI_{invoice.number}.xml"'
    return response


@login_required
@tenant_required
@permission_required('finance')
def invoice_from_sale(request, sale_id):
    sale = get_object_or_404(
        Sale.objects.for_org(request.organization).filter(status='paid'),
        id=sale_id,
    )
    if sale.invoices.filter(cfdi_status='stamped').exists():
        messages.info(request, 'Esta venta ya tiene factura timbrada.')
        return redirect('sales:sale_detail', pk=sale_id)

    if request.method == 'POST':
        form = InvoiceFromSaleForm(request.POST, organization=request.organization)
        if form.is_valid():
            customer = form.cleaned_data['customer']
            invoice = cfdi_service.create_invoice_from_sale(
                sale, customer, request.organization
            )
            messages.success(request, f'Factura {invoice.number} creada. Puedes timbrarla ahora.')
            return redirect('finance:invoice_detail', pk=invoice.pk)
    else:
        form = InvoiceFromSaleForm(organization=request.organization)

    return render(request, 'finance/invoice_from_sale.html', {
        'form': form,
        'sale': sale,
    })


@login_required
@tenant_required
@permission_required('finance')
def income_list(request):
    incomes = Income.objects.for_org(request.organization).select_related('customer', 'invoice')
    return render(request, 'finance/income_list.html', {'incomes': incomes})


@login_required
@tenant_required
@permission_required('finance')
def expense_list(request):
    expenses = Expense.objects.for_org(request.organization)
    return render(request, 'finance/expense_list.html', {'expenses': expenses})


@login_required
@tenant_required
@permission_required('finance')
@require_GET
def api_finance_stats(request):
    """Finance analytics API endpoint."""
    org = request.organization
    today = timezone.localdate()
    week_ago = today - timedelta(days=7)
    month_ago = today - timedelta(days=30)

    def total(queryset, field='amount'):
        return queryset.aggregate(Sum(field))[f'{field}__sum'] or 0

    def mine(queryset):
        return limit(queryset, request.user, org)

    # Datos de facturación
    total_invoices = Invoice.objects.for_org(org).count()
    stamped = Invoice.objects.for_org(org).filter(cfdi_status='stamped').count()

    # Datos de ingresos y gastos
    incomes = active(mine(Income.objects.for_org(org)))
    expenses = active(mine(Expense.objects.for_org(org)))
    total_income = total(incomes)
    total_expense = total(expenses)

    # Datos de ventas
    sales = mine(Sale.objects.for_org(org).filter(status='paid'))

    return JsonResponse({
        'total_invoices': total_invoices,
        'stamped_invoices': stamped,
        'total_income': float(total_income),
        'total_expense': float(total_expense),
        'balance': float(total_income - total_expense),
        'income_month': float(total(incomes.filter(date__gte=month_ago))),
        'expense_month': float(total(expenses.filter(date__gte=month_ago))),
        'total_sales': float(total(sales, 'total')),
        'sales_count': sales.count(),
        'sales_today': float(total(sales.filter(created_at__date=today), 'total')),
        'sales_week': float(total(sales.filter(created_at__date__gte=week_ago), 'total')),
        'sales_month': float(total(sales.filter(created_at__date__gte=month_ago), 'total')),
    })
