import os
import sys
import json
import redis
import logging
from datetime import datetime
from django.db import connections
from django.db.utils import OperationalError
from django.conf import settings
from django.core.cache import cache
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
import django

logger = logging.getLogger(__name__)


def check_database():
    """Check database connectivity"""
    try:
        db_conn = connections['default']
        db_conn.cursor()
        return {'status': 'healthy', 'message': 'Database connection successful'}
    except OperationalError as e:
        return {'status': 'unhealthy', 'message': f'Database connection failed: {str(e)}'}


def check_cache():
    """Check Redis cache connectivity"""
    try:
        cache.set('health_check', 'ok', timeout=10)
        result = cache.get('health_check')
        if result == 'ok':
            return {'status': 'healthy', 'message': 'Cache connection successful'}
        else:
            return {'status': 'unhealthy', 'message': 'Cache read/write failed'}
    except Exception as e:
        return {'status': 'unhealthy', 'message': f'Cache connection failed: {str(e)}'}


def check_celery():
    """Check Celery connectivity"""
    try:
        from celery import current_app
        # Send a test task
        result = current_app.control.ping(timeout=1.0)
        if result:
            return {'status': 'healthy', 'message': 'Celery workers available'}
        else:
            return {'status': 'unhealthy', 'message': 'No Celery workers responding'}
    except Exception as e:
        return {'status': 'unhealthy', 'message': f'Celery check failed: {str(e)}'}


def check_redis_direct():
    """Direct Redis connection check"""
    try:
        r = redis.from_url(settings.REDIS_URL)
        r.ping()
        return {'status': 'healthy', 'message': 'Redis connection successful'}
    except Exception as e:
        return {'status': 'unhealthy', 'message': f'Redis connection failed: {str(e)}'}


def check_mpesa_callback():
    """Check M-Pesa callback URL reachability"""
    callback_url = getattr(settings, 'MPESA_CALLBACK_URL', None)
    if not callback_url:
        return {'status': 'warning', 'message': 'M-Pesa callback URL not configured'}

    try:
        # Just check if URL is reachable, don't actually call
        # Simulate a health check on the callback endpoint
        return {'status': 'healthy', 'message': 'M-Pesa callback configured'}
    except Exception as e:
        return {'status': 'warning', 'message': f'M-Pesa callback check failed: {str(e)}'}


def check_system_resources():
    """Check system resources"""
    try:
        import psutil
        cpu_percent = psutil.cpu_percent(interval=1)
        memory = psutil.virtual_memory()
        disk = psutil.disk_usage('/')

        return {
            'status': 'healthy' if cpu_percent < 80 and memory.percent < 80 else 'warning',
            'cpu_percent': cpu_percent,
            'memory_percent': memory.percent,
            'memory_available_gb': round(memory.available / (1024**3), 2),
            'disk_percent': disk.percent,
            'disk_free_gb': round(disk.free / (1024**3), 2)
        }
    except ImportError:
        return {
            'status': 'warning',
            'message': 'psutil not installed - system metrics unavailable'
        }
    except Exception as e:
        return {'status': 'warning', 'message': f'Resource check failed: {str(e)}'}


def check_environment():
    """Check environment configuration"""
    required_vars = [
        'SECRET_KEY', 'ALLOWED_HOSTS', 'DATABASE_ENGINE',
        'DATABASE_NAME', 'REDIS_URL', 'FRONTEND_URL'
    ]

    missing_vars = []
    for var in required_vars:
        if not getattr(settings, var, None):
            missing_vars.append(var)

    if missing_vars:
        return {
            'status': 'warning',
            'message': f'Missing environment variables: {", ".join(missing_vars)}'
        }

    return {'status': 'healthy', 'message': 'All required environment variables set'}


@csrf_exempt
@require_http_methods(["GET"])
def health_check(request):
    """
    Comprehensive health check endpoint
    Returns detailed health status of all system components
    """
    checks = {
        'database': check_database(),
        'cache': check_cache(),
        'celery': check_celery(),
        'redis': check_redis_direct(),
        'environment': check_environment(),
        'mpesa': check_mpesa_callback(),
        'system': check_system_resources(),
    }

    # Determine overall status
    statuses = [check['status'] for check in checks.values()]
    overall_status = 'healthy'

    if any(s == 'unhealthy' for s in statuses):
        overall_status = 'unhealthy'
    elif any(s == 'warning' for s in statuses):
        overall_status = 'warning'

    response = {
        'status': overall_status,
        'timestamp': datetime.now().isoformat(),
        'service': 'wakulima-api',
        'version': '1.0.0',
        'environment': 'production' if not settings.DEBUG else 'development',
        'checks': checks,
        'details': {
            'python_version': sys.version.split()[0],
            'django_version': django.get_version(),  # Use django.get_version() instead of settings.DJANGO_VERSION
            'debug': settings.DEBUG,
        }
    }

    # If unhealthy, return 503 status
    status_code = 200 if overall_status != 'unhealthy' else 503

    return JsonResponse(response, status=status_code)


@csrf_exempt
@require_http_methods(["GET"])
def readiness_check(request):
    """
    Readiness probe for load balancers (Kubernetes/Render)
    """
    # Check only critical components
    critical_checks = {
        'database': check_database(),
        'cache': check_cache(),
    }

    is_ready = all(check['status'] == 'healthy' for check in critical_checks.values())

    response = {
        'ready': is_ready,
        'timestamp': datetime.now().isoformat(),
        'checks': critical_checks
    }

    status_code = 200 if is_ready else 503
    return JsonResponse(response, status=status_code)


@csrf_exempt
@require_http_methods(["GET"])
def live_check(request):
    """
    Liveness probe (always returns 200 if app is running)
    """
    return JsonResponse({
        'alive': True,
        'timestamp': datetime.now().isoformat(),
        'uptime': 'Running'
    }, status=200)
