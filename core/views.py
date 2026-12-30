from pathlib import Path
import logging
from csp.decorators import csp_update
from django.shortcuts import render, redirect
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.validators import validate_ipv46_address
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse, HttpResponseNotFound, HttpResponseServerError, JsonResponse
from django.urls import reverse
from django.conf import settings
from django.core.files.storage import default_storage

from core import home
from core.antispam import client_ip
from apps.billing import plans
from apps.billing.services import founder_spots_left, start_trial
from apps.inventory.profiles import BUSINESS_CHOICES, GENERAL, apply_profiles
from apps.users.forms import OrganizationRegistrationForm, UsernameRecoveryForm
from apps.users.models import AuditLog, Organization, Membership, Branch

logger = logging.getLogger(__name__)


# La venta de ejemplo que muestra la portada por cada giro: producto, cómo se vende, cantidad e importe.
GIRO_EXAMPLES = {
    'abarrotes': ('Huevo', 'por kilo', '0.476 kg', '$20'),
    'ferreteria': ('Clavo de 2 pulgadas', 'por kilo', '0.250 kg', '$14'),
    'cremeria': ('Queso panela', 'por kilo', '0.312 kg', '$50'),
    'fruteria': ('Jitomate', 'por kilo', '1.200 kg', '$36'),
    'carniceria': ('Bistec de res', 'por kilo', '0.500 kg', '$110'),
    'papeleria': ('Cartulina', 'por pieza', '6 piezas', '$42'),
    'farmacia': ('Gasa estéril', 'por caja', '1 caja', '$38'),
    'materias_primas': ('Harina', 'por kilo', '2.000 kg', '$44'),
    'jarceria': ('Cloro a granel', 'por litro', '3 litros', '$39'),
    'refaccionaria': ('Bujía', 'por pieza', '4 piezas', '$240'),
    'materiales': ('Cemento', 'por bulto', '5 bultos', '$1,225'),
}


@csp_update({'frame-src': ['https://www.google.com/maps/embed']})  # el mapa de Contacto
def landing_page(request):
    try:
        return render(request, 'landing.html', {
            'giros': [
                dict(zip(('label', 'product', 'how', 'qty', 'total'),
                         (label, *GIRO_EXAMPLES.get(key, ('Producto', 'por pieza', '1 pieza', '$10')))))
                for key, label in BUSINESS_CHOICES if key != GENERAL
            ],
            'plans': plans.PLANS.values(),
            'founder_left': founder_spots_left(),
            'founder_spots': plans.FOUNDER_SPOTS,
            'installation_from': plans.INSTALLATION_FROM,
            'trial_days': plans.TRIAL_DAYS,
        })
    except Exception as e:
        logger.exception('Error en landing page: %s', e)
        return HttpResponseServerError('Ocurrió un error, por favor intenta más tarde.')


def empresa_page(request):
    try:
        return render(request, 'empresa.html')
    except Exception as e:
        logger.exception('Error en empresa page: %s', e)
        return HttpResponseServerError('Ocurrió un error, por favor intenta más tarde.')


def favicon(request):
    path = Path(settings.BASE_DIR) / 'static' / 'img' / 'favicon.png'
    return FileResponse(open(path, 'rb'), content_type='image/png')


PUBLIC_PAGES = ('landing', 'empresa', 'download', 'register', 'login', 'privacy', 'terms')


def robots_txt(request):
    lines = [
        'User-agent: *', 'Disallow: /admin/', 'Disallow: /dashboard/',
        f"Sitemap: {request.build_absolute_uri(reverse('sitemap'))}",
    ]
    return HttpResponse('\n'.join(lines) + '\n', content_type='text/plain')


def sitemap_xml(request):
    urls = ''.join(f'<url><loc>{request.build_absolute_uri(reverse(name))}</loc></url>' for name in PUBLIC_PAGES)
    xml = f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'
    return HttpResponse(xml, content_type='application/xml')


def serve_sw(request):
    try:
        sw_path = Path(settings.BASE_DIR) / 'static' / 'sw.js'
        if not sw_path.exists():
            raise Http404
        return FileResponse(open(sw_path, 'rb'), content_type='application/javascript')
    except Exception as e:
        logger.exception('Error al servir sw.js: %s', e)
        raise Http404


def version(request):
    response = JsonResponse({'version': settings.APP_VERSION})
    response['Cache-Control'] = 'no-store'
    return response


def assetlinks(request):
    """Con esto Android comprueba que la app es de este sitio y la abre sin barra del navegador."""
    if not settings.ANDROID_CERT_SHA256:
        return HttpResponseNotFound()
    return JsonResponse([{
        'relation': ['delegate_permission/common.handle_all_urls'],
        'target': {
            'namespace': 'android_app',
            'package_name': settings.ANDROID_PACKAGE,
            'sha256_cert_fingerprints': settings.ANDROID_CERT_SHA256,
        },
    }], safe=False)


def serve_manifest(request):
    try:
        manifest_path = Path(settings.BASE_DIR) / 'static' / 'manifest.json'
        if not manifest_path.exists():
            raise Http404
        return FileResponse(open(manifest_path, 'rb'), content_type='application/manifest+json')
    except Exception as e:
        logger.exception('Error al servir manifest.json: %s', e)
        raise Http404


@login_required
def dashboard(request):
    try:
        context = {}
        if request.organization:
            from apps.inventory.models import Product, Stock
            from apps.sales.models import Sale, SaleItem
            from django.db.models import F, Sum, Count, Q
            from django.utils import timezone
            from datetime import timedelta
            from django.core.cache import cache

            # Usar cache por 5 minutos
            # El administrador central ve toda la empresa aunque tenga una sucursal activa: su
            # tablero no puede compartir caché con el de un usuario de esa sucursal.
            scope = 'all' if request.user_role == 'admin_central' or not request.branch else request.branch.id
            cache_key = f'dashboard_{request.organization.id}_{scope}'
            def live(data):
                # Fuera de la caché: depende del rol, y quien acaba de anotar algo quiere verlo.
                sales = Sale.objects.for_org(request.organization).filter(status='paid')
                if request.user_role != 'admin_central' and request.branch:
                    sales = sales.filter(branch=request.branch)
                extra = {**home.latest_and_branches(request, sales), **home.team(request)}
                if request.user_role == 'admin_central':
                    month = timezone.localdate().replace(day=1)
                    sold = sales.filter(created_at__date__gte=month).aggregate(total=Sum('total'))['total']
                    extra['goal'] = home.goal(request.organization, sold or 0)
                return {**data, **extra, 'pending': home.pending(request), 'money': home.month_money(request)}

            cached = cache.get(cache_key)
            if cached:
                return render(request, 'dashboard.html', live(cached))

            # Fecha local: created_at__date también se compara en la zona de México.
            today = timezone.localdate()
            week_start = today - timedelta(days=today.weekday())
            month_start = today.replace(day=1)

            sales_qs = Sale.objects.for_org(request.organization).filter(status='paid')
            if request.user_role != 'admin_central' and request.branch:
                sales_qs = sales_qs.filter(branch=request.branch)

            # Una única query con agregaciones
            periods = {
                'today': Q(created_at__date=today),
                'week': Q(created_at__date__gte=week_start),
                'month': Q(created_at__date__gte=month_start),
            }
            kpis = sales_qs.aggregate(
                **{f'sales_{name}': Count('pk', filter=when) for name, when in periods.items()},
                **{f'revenue_{name}': Sum('total', filter=when) for name, when in periods.items()},
            )

            context.update(kpis)
            context.update(home.week_numbers(sales_qs, today))

            # Inventario - 2 queries
            try:
                context['total_products'] = Product.objects.for_org(request.organization).count()
                # La misma regla que la pantalla de existencias bajas: el mínimo de cada
                # producto y, fuera del administrador central, solo la sucursal propia.
                low_stock_qs = Stock.objects.for_org(request.organization).filter(
                    quantity__lte=F('min_quantity')
                ).select_related('product', 'branch').order_by('quantity', 'product__name')
                if request.user_role != 'admin_central' and request.branch:
                    low_stock_qs = low_stock_qs.filter(branch=request.branch)
                context['low_stock'] = low_stock_qs.count()
                context['out_of_stock'] = low_stock_qs.filter(quantity__lte=0).count()
                context['running_low'] = context['low_stock'] - context['out_of_stock']
                context['low_stock_items'] = list(low_stock_qs[:5])
            except Exception as e:
                logger.warning('Error en inventario: %s', e)
                context['total_products'] = 0
                context['low_stock'] = 0
                context['out_of_stock'] = 0
                context['low_stock_items'] = []

            # Top 5 productos - 1 query optimizada
            try:
                sales_month_qs = sales_qs.filter(created_at__date__gte=month_start)
                context['top_products'] = list(
                    SaleItem.objects
                    .filter(sale__in=sales_month_qs)
                    # Por producto, no por nombre: dos homónimos pueden tener otra unidad.
                    .values('product_id', 'product__name', 'product__base_unit', 'product__image')
                    .annotate(total_qty=Sum('base_quantity'), total_revenue=Sum('total'))
                    # Por dinero: las barras comparan pesos, no kilos contra piezas.
                    .order_by('-total_revenue')[:5]
                )
                best = max((row['total_revenue'] for row in context['top_products']), default=0)
                for row in context['top_products']:
                    name = row.pop('product__image')
                    row['image_url'] = default_storage.url(name) if name else ''
                    row['pct'] = int(round(row['total_revenue'] / best * 100)) if best > 0 else 0
            except Exception as e:
                logger.warning('Error en top productos: %s', e)
                context['top_products'] = []

            # Cachear por 5 minutos
            cache.set(cache_key, context, 300)
            context = live(context)

        return render(request, 'dashboard.html', context)
    except Exception as e:
        logger.exception('Error en dashboard: %s', e)
        messages.error(request, 'Ocurrió un error al cargar el dashboard.')
        return redirect('landing')


# Versión de /privacidad/ y /terminos/. Cámbiala junto con la fecha que muestran esas páginas.
LEGAL_VERSION = '2026-12-27'


def record_acceptance(request, user, organization):
    """Deja constancia del consentimiento expreso que dio la casilla del registro."""
    ip = client_ip(None, request)
    try:
        validate_ipv46_address(ip)
    except ValidationError:
        ip = None
    AuditLog.objects.create(
        organization=organization, user=user, action='other', model_name='Aceptación legal',
        object_repr=f'Aviso de privacidad y términos, versión {LEGAL_VERSION}',
        ip_address=ip, user_agent=request.META.get('HTTP_USER_AGENT', '')[:500],
        request_path=request.path, request_method=request.method,
    )


@transaction.atomic
def register(request):
    try:
        if request.method == 'POST':
            form = OrganizationRegistrationForm(request.POST)
            if form.is_valid():
                rfc = form.cleaned_data['rfc'].upper()
                # Verificar si la organización ya existe
                existing_org = Organization.objects.filter(rfc=rfc).first()
                
                if existing_org:
                    # La organización ya existe: mostrar mensaje
                    messages.warning(
                        request, 
                        f'¡La organización con RFC {rfc} ya está registrada! '
                        f'Si perteneces a esta empresa, por favor contacta a un administrador de {existing_org.name} '
                        f'para que te envíe una invitación.'
                    )
                    return render(request, 'registration/register.html', {'form': form, 'existing_org': existing_org})
                
                # La organización no existe: crearla normalmente
                try:
                    # Bloque propio: el except de abajo se traga el error, y sin este punto de
                    # guardado lo que se alcanzó a crear quedaba a medias.
                    with transaction.atomic():
                        org = Organization.objects.create(
                            name=form.cleaned_data['organization_name'],
                            rfc=rfc,
                            razon_social=form.cleaned_data['razon_social'],
                            regimen_fiscal=form.cleaned_data['regimen_fiscal'],
                            codigo_postal=form.cleaned_data['codigo_postal'],
                            business_types=form.cleaned_data['business_types'],
                        )
                        Branch.objects.create(
                            organization=org,
                            name=form.cleaned_data['branch_name'],
                            codigo_postal=form.cleaned_data['codigo_postal'],
                            is_main=True,
                        )
                        user = form.save()
                        Membership.objects.create(
                            user=user,
                            organization=org,
                            role='admin_central',
                        )
                        apply_profiles(org, org.business_types)
                        start_trial(org)
                        record_acceptance(request, user, org)
                    login(request, user)
                    messages.success(request, f'¡Bienvenido a ProcessNova! Tu empresa {org.name} ha sido creada.')
                    return redirect('dashboard')
                except Exception as e:
                    logger.exception('Error al crear organización/usuario en registro: %s', e)
                    messages.error(request, 'Ocurrió un error al crear tu cuenta. Por favor, intenta nuevamente.')
        else:
            form = OrganizationRegistrationForm()
        return render(request, 'registration/register.html', {'form': form})
    except Exception as e:
        logger.exception('Error en registro: %s', e)
        messages.error(request, 'Ocurrió un error en el registro.')
        return redirect('landing')


def username_recovery(request):
    try:
        if request.method == 'POST':
            form = UsernameRecoveryForm(request.POST)
            if form.is_valid():
                form.send_username_email()
                return redirect('username_recovery_done')
        else:
            form = UsernameRecoveryForm()
        return render(request, 'registration/username_recovery_form.html', {'form': form})
    except Exception as e:
        logger.exception('Error en recuperación de usuario: %s', e)
        messages.error(request, 'Ocurrió un error. Por favor, intenta más tarde.')
        return redirect('login')


def username_recovery_done(request):
    try:
        return render(request, 'registration/username_recovery_done.html')
    except Exception as e:
        logger.exception('Error en username_recovery_done: %s', e)
        return redirect('login')
