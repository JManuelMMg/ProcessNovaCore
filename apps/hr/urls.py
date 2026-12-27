from django.urls import path
from . import views

app_name = 'hr'

urlpatterns = [
    path('', views.employee_list, name='employee_list'),
    path('employees/create/', views.employee_create, name='employee_create'),
    path('employees/<int:pk>/', views.employee_detail, name='employee_detail'),
    path('employees/<int:pk>/edit/', views.employee_edit, name='employee_edit'),
    path('permissions/', views.permission_list, name='permissions'),
    path('departments/', views.department_list, name='department_list'),
    path('departments/create/', views.department_create, name='department_create'),
    path('departments/<int:pk>/edit/', views.department_edit, name='department_edit'),
    path('attendance/', views.attendance, name='attendance'),
    path('leave/', views.leave_list, name='leave_list'),
    path('leave/<int:pk>/decide/', views.leave_decide, name='leave_decide'),
    path('payroll/', views.payroll_list, name='payroll_list'),
    path('payroll/<int:pk>/', views.payroll_detail, name='payroll_detail'),
    path('analytics/', views.hr_analytics, name='hr_analytics'),
    path('api/stats/', views.api_hr_stats, name='api_hr_stats'),
]
