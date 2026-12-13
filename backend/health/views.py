# health/views.py
from django.http import JsonResponse, HttpResponse
from django.db import connection
from django.conf import settings
from django.core.cache import cache
import json
import time
import logging

logger = logging.getLogger(__name__)

def health_check(request):
    """Simple health check - just return 200 OK"""
    return HttpResponse("healthy", content_type="text/plain")

def health_check_detailed(request):
    """Detailed health check with database, cache, and system tests"""
    health_data = {
        "status": "healthy",
        "timestamp": int(time.time()),
        "checks": {}
    }
    
    overall_healthy = True
    
    # Database check
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            result = cursor.fetchone()
            if result and result[0] == 1:
                health_data["checks"]["database"] = {"status": "healthy", "response_time_ms": 0}
            else:
                raise Exception("Database query returned unexpected result")
    except Exception as e:
        health_data["checks"]["database"] = {
            "status": "unhealthy", 
            "error": str(e)
        }
        overall_healthy = False
        logger.error(f"Database health check failed: {e}")
    
    # Cache check (if Redis/Memcached is configured)
    try:
        cache_key = "health_check_test"
        cache_value = "test_value"
        cache.set(cache_key, cache_value, 30)
        retrieved_value = cache.get(cache_key)
        
        if retrieved_value == cache_value:
            health_data["checks"]["cache"] = {"status": "healthy"}
            cache.delete(cache_key)  # Clean up
        else:
            raise Exception("Cache test failed - value mismatch")
    except Exception as e:
        health_data["checks"]["cache"] = {
            "status": "unhealthy", 
            "error": str(e)
        }
        # Cache failure might not be critical for basic functionality
        logger.warning(f"Cache health check failed: {e}")
    
    # Application settings check
    try:
        # Check critical settings
        critical_settings = ['SECRET_KEY', 'DATABASES']
        for setting_name in critical_settings:
            if not hasattr(settings, setting_name):
                raise Exception(f"Critical setting {setting_name} is missing")
        
        health_data["checks"]["settings"] = {"status": "healthy"}
    except Exception as e:
        health_data["checks"]["settings"] = {
            "status": "unhealthy", 
            "error": str(e)
        }
        overall_healthy = False
        logger.error(f"Settings health check failed: {e}")
    
    # Set overall status
    health_data["status"] = "healthy" if overall_healthy else "unhealthy"
    
    # Add environment info (non-sensitive)
    health_data["environment"] = {
        "debug": settings.DEBUG,
        "python_version": f"{settings.sys.version_info.major}.{settings.sys.version_info.minor}" if hasattr(settings, 'sys') else "unknown"
    }
    
    status_code = 200 if overall_healthy else 503
    return JsonResponse(health_data, status=status_code)

def readiness_check(request):
    """Kubernetes/Docker readiness check"""
    try:
        # Test database connection
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        
        return JsonResponse({"status": "ready"}, status=200)
    except Exception as e:
        logger.error(f"Readiness check failed: {e}")
        return JsonResponse({"status": "not ready", "error": str(e)}, status=503)

def liveness_check(request):
    """Kubernetes/Docker liveness check - minimal check"""
    return JsonResponse({"status": "alive"}, status=200)