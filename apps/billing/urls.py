from django.urls import path

from . import views

app_name = 'billing'

urlpatterns = [
    path('', views.plan, name='plan'),
    path('pagar/', views.pay, name='pay'),
    path('gratis/', views.free, name='free'),
    path('<int:pk>/comprobar/', views.check, name='check'),
]
