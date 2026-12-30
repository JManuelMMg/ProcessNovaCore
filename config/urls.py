"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.views.generic import TemplateView
from core import views
from apps.users import google, views as user_views
from apps.users import deletion_views
from core.sales_goal import set_sales_goal
from apps.billing.webhook import pey_webhook
from core.auth_views import SafePasswordResetView
from core.antispam import limit_posts


from django.views.generic import RedirectView


urlpatterns = [
    path('admin/login/', limit_posts('admin-ip', '10/m')(
        limit_posts('admin-user', '10/m', key='post:username')(admin.site.login))),
    path('admin/', admin.site.urls),
    path('favicon.ico', views.favicon),
    path('robots.txt', views.robots_txt, name='robots'),
    path('sitemap.xml', views.sitemap_xml, name='sitemap'),
    path('privacidad/', TemplateView.as_view(template_name='legal/privacy.html'), name='privacy'),
    path('terminos/', TemplateView.as_view(template_name='legal/terms.html'), name='terms'),
    path('sw.js', views.serve_sw, name='sw'),
    path('version.json', views.version, name='version'),
    path('descargar/', TemplateView.as_view(
        template_name='download.html', extra_context={'install_page': True}), name='download'),
    path('manifest.json', views.serve_manifest, name='manifest'),
    path('.well-known/assetlinks.json', views.assetlinks, name='assetlinks'),
    path('', views.landing_page, name='landing'),
    path('landing.html', RedirectView.as_view(pattern_name='landing', permanent=True)),
    path('empresa/', views.empresa_page, name='empresa'),
    path('empresa.html', RedirectView.as_view(pattern_name='empresa', permanent=True)),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('meta-del-mes/', set_sales_goal, name='sales_goal'),
    path('profile/', user_views.user_profile, name='user_profile'),
    path('profile/eliminar/', limit_posts('delete-account', '10/h')(deletion_views.delete_account),
         name='delete_account'),
    path('profile/eliminar/confirmar/<str:token>/', limit_posts('delete-confirm', '10/h')(deletion_views.confirm),
         name='delete_account_confirm'),
    path('cuenta-eliminada/', deletion_views.deleted, name='account_deleted'),
    path('eliminar-cuenta/', TemplateView.as_view(
        template_name='users/account_deletion_info.html', extra_context={'days': 7}),
        name='account_deletion_info'),
    path('password-change/', 
         auth_views.PasswordChangeView.as_view(
             template_name='registration/password_change_form.html',
             success_url='/profile/'
         ), 
         name='password_change'),
    path('login/', limit_posts('login-ip', '30/m')(limit_posts('login-user', '10/m', key='post:username')(
        auth_views.LoginView.as_view(template_name='registration/login.html'))), name='login'),
    path('google/', google.start, name='google_start'),
    path('google/callback/', google.callback, name='google_callback'),
    path('google/perfil/', limit_posts('register', '10/h')(google.complete), name='google_complete'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('register/', limit_posts('register', '10/h')(views.register), name='register'),
    # Recuperación de usuario
    path('username-recovery/', limit_posts('username', '10/h')(views.username_recovery), name='username_recovery'),
    path('username-recovery/done/', views.username_recovery_done, name='username_recovery_done'),
    # Recuperación de contraseña (con manejo seguro de errores)
    path('password-reset/', 
         limit_posts('password', '10/h')(SafePasswordResetView.as_view(
             template_name='registration/password_reset_form.html',
             email_template_name='registration/password_reset_email.html',
             subject_template_name='registration/password_reset_subject.txt'
         )), 
         name='password_reset'),
    path('password-reset/done/', 
         auth_views.PasswordResetDoneView.as_view(
             template_name='registration/password_reset_done.html'
         ), 
         name='password_reset_done'),
    path('reset/<uidb64>/<token>/', 
         auth_views.PasswordResetConfirmView.as_view(
             template_name='registration/password_reset_confirm.html'
         ), 
         name='password_reset_confirm'),
    path('reset/done/', 
         auth_views.PasswordResetCompleteView.as_view(
             template_name='registration/password_reset_complete.html'
         ), 
         name='password_reset_complete'),
    path('ai/', include('apps.ai_engine.urls', namespace='ai_engine')),
    path('inventory/', include('apps.inventory.urls', namespace='inventory')),
    path('crm/', include('apps.crm.urls', namespace='crm')),
    path('finance/', include('apps.finance.urls', namespace='finance')),
    path('purchases/', include('apps.inventory.purchase_urls', namespace='purchases')),
    path('hr/', include('apps.hr.urls', namespace='hr')),
    path('logistics/', include('apps.logistics.urls', namespace='logistics')),
    path('notifications/', include('apps.notifications.urls', namespace='notifications')),
    path('sales/', include('apps.sales.urls', namespace='sales')),
    path('users/', include('apps.users.urls', namespace='users')),
    path('api/webhooks/pey', pey_webhook, name='pey_webhook'),
    path('plan/', include('apps.billing.urls', namespace='billing')),
]

# Servir media files solo en desarrollo
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
