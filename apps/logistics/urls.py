from django.urls import path
from . import views

app_name = 'logistics'

urlpatterns = [
    path('', views.order_list, name='order_list'),
    path('orders/new/', views.order_create, name='order_create'),
    path('orders/<int:pk>/', views.order_detail, name='order_detail'),
    path('orders/<int:pk>/fulfill/', views.order_fulfill, name='order_fulfill'),
    path('shipments/', views.shipment_list, name='shipment_list'),
    path('shipments/<int:pk>/', views.shipment_detail, name='shipment_detail'),
    path('shipments/<int:pk>/update-status/', views.update_shipment_status, name='update_shipment_status'),
    path('orders/<int:order_id>/ship/', views.shipment_create, name='shipment_create'),
    path('routes/', views.route_list, name='route_list'),
    path('routes/new/', views.route_create, name='route_create'),
    path('routes/<int:pk>/edit/', views.route_edit, name='route_edit'),
    path('carriers/new/', views.carrier_create, name='carrier_create'),
    path('carriers/<int:pk>/edit/', views.carrier_edit, name='carrier_edit'),
    path('carriers/', views.carrier_list, name='carrier_list'),
    path('vehicles/', views.vehicle_list, name='vehicle_list'),
    path('vehicles/new/', views.vehicle_create, name='vehicle_create'),
    path('vehicles/<int:pk>/', views.vehicle_detail, name='vehicle_detail'),
    path('vehicles/<int:pk>/edit/', views.vehicle_edit, name='vehicle_edit'),
    path('analytics/', views.logistics_analytics, name='logistics_analytics'),
    path('api/stats/', views.api_logistics_stats, name='api_logistics_stats'),
]
