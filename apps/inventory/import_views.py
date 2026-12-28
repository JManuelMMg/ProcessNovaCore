"""Subir un archivo, revisar lo que va a pasar y confirmar."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET

from core.permissions import permission_required, tenant_required

from . import importing

SALT = 'inventory.import'


def _manager(view):
    return login_required(tenant_required(permission_required('inventory_edit')(view)))


@_manager
def product_import(request):
    org, branch = request.organization, request.branch
    context = {'max_rows': importing.MAX_ROWS, 'branch': branch}
    if request.method == 'POST' and request.POST.get('payload'):
        # La revisión viaja firmada en la página: no se guarda el archivo en el servidor.
        try:
            data = signing.loads(request.POST['payload'], salt=SALT, max_age=3600)
        except signing.BadSignature:
            data = None
        if not data or data['org'] != org.pk:
            messages.error(request, 'La revisión caducó. Sube el archivo otra vez.')
            return redirect('inventory:product_import')
        results = importing.process(org, branch, request.user, data['rows'], save=True)
        new = sum(r['action'] == 'new' for r in results)
        updated = sum(r['action'] == 'update' for r in results)
        context.update(done=True, new=new, updated=updated, failed=[r for r in results if r['error']])
    elif request.method == 'POST':
        uploaded = request.FILES.get('file')
        try:
            if not uploaded:
                raise importing.ImportFileError('Elige un archivo.')
            rows = importing.read_rows(uploaded)
        except importing.ImportFileError as error:
            context['error'] = str(error)
        else:
            results = importing.process(org, branch, request.user, rows, save=False)
            good = [row for row, result in zip(rows, results) if not result['error']]
            context.update(
                preview=True,
                new=sum(r['action'] == 'new' for r in results),
                updated=sum(r['action'] == 'update' for r in results),
                failed=[r for r in results if r['error']],
                sample=[r for r in results if not r['error']][:20],
                payload=signing.dumps({'org': org.pk, 'rows': good}, salt=SALT, compress=True) if good else '',
            )
    return render(request, 'inventory/product_import.html', context)


@_manager
@require_GET
def product_import_template(request):
    response = HttpResponse(
        importing.template_file(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="productos.xlsx"'
    return response
