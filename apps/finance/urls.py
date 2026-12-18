from django.urls import path
from . import views

app_name = 'finance'

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('invoices/', views.invoice_list, name='invoice_list'),
    path('invoices/<int:pk>/', views.invoice_detail, name='invoice_detail'),
    path('invoices/<int:pk>/stamp/', views.invoice_stamp, name='invoice_stamp'),
    path('invoices/<int:pk>/xml/', views.invoice_download_xml, name='invoice_download_xml'),
    path('invoices/from-sale/<int:sale_id>/', views.invoice_from_sale, name='invoice_from_sale'),
    path('incomes/', views.income_list, name='income_list'),
    path('incomes/<int:pk>/edit/', views.income_edit, name='income_edit'),
    path('incomes/<int:pk>/void/', views.income_void, name='income_void'),
    path('expenses/', views.expense_list, name='expense_list'),
    path('expenses/<int:pk>/edit/', views.expense_edit, name='expense_edit'),
    path('expenses/<int:pk>/void/', views.expense_void, name='expense_void'),
    path('api/stats/', views.api_finance_stats, name='api_finance_stats'),
]
