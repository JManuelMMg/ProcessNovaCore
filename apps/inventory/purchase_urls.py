from django.urls import path

from . import purchase_views as views

app_name = 'purchases'

urlpatterns = [
    path('', views.purchase_list, name='list'),
    path('new/', views.purchase_new, name='new'),
    path('<int:pk>/pay/', views.purchase_pay, name='pay'),
    path('<int:pk>/void/', views.purchase_void, name='void'),
    path('suppliers/', views.supplier_list, name='suppliers'),
    path('suppliers/<int:pk>/', views.supplier_list, name='supplier_edit'),
]
