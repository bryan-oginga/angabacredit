# health/urls.py
from django.urls import path
from . import views

app_name = 'health'

urlpatterns = [
    # Simple health check for load balancers/monitoring
    path('', views.health_check, name='health_check'),
    path('check/', views.health_check, name='health_check_simple'),
    
    # Detailed health check for monitoring systems
    path('detailed/', views.health_check_detailed, name='health_check_detailed'),
    
    # Kubernetes/Docker specific checks
    path('ready/', views.readiness_check, name='readiness_check'),
    path('live/', views.liveness_check, name='liveness_check'),
]