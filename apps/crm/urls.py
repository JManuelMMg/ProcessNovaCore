from django.urls import path, reverse_lazy
from django.views.generic import RedirectView

from . import loyalty_views, views

app_name = 'crm'


def _to(name):
    return RedirectView.as_view(url=reverse_lazy(name), permanent=False)


urlpatterns = [
    path('', views.customer_list, name='customer_list'),
    path('sin-venir/', views.gone_list, name='gone_list'),
    path('puntos/', loyalty_views.points, name='points'),
    path('customers/<int:pk>/canjear/', loyalty_views.redeem, name='redeem'),
    path('fiado/', views.debt_list, name='debt_list'),
    path('segments/', views.segment_list, name='segment_list'),
    path('customers/new/', views.customer_create, name='customer_create'),
    path('customers/<int:pk>/', views.customer_detail, name='customer_detail'),
    path('customers/<int:pk>/edit/', views.customer_edit, name='customer_edit'),
    path('customers/<int:pk>/payment/', views.customer_payment, name='customer_payment'),
    path('customers/<int:pk>/delete/', views.customer_delete, name='customer_delete'),
    path('api/customers/search/', views.api_customer_search, name='api_customer_search'),
    path('customers/<int:pk>/notes/', views.customer_note, name='customer_note'),
    path('customers/<int:pk>/whatsapp/', views.customer_whatsapp, name='customer_whatsapp'),

    # Prospectos, oportunidades, campañas, analítica e interacciones se quitaron:
    # quien tenga guardada alguna de estas direcciones llega a Clientes.
    path('segments/new/', _to('crm:segment_list'), name='segment_create'),
    path('leads/', _to('crm:customer_list')),
    path('leads/new/', _to('crm:customer_list')),
    path('leads/<int:pk>/', _to('crm:customer_list')),
    path('opportunities/', _to('crm:customer_list')),
    path('opportunities/new/', _to('crm:customer_list')),
    path('campaigns/', _to('crm:customer_list')),
    path('campaigns/new/', _to('crm:customer_list')),
    path('interactions/', _to('crm:customer_list')),
    path('interactions/new/', _to('crm:customer_list')),
    path('analytics/', _to('crm:customer_list')),
]
