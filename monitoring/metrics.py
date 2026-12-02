import os
import time
import logging
from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

# Try to import prometheus_client, fallback to dummy if not available
try:
    from prometheus_client import (
        Counter, Gauge, Histogram, Summary, Info,
        generate_latest, CONTENT_TYPE_LATEST, REGISTRY
    )
    PROMETHEUS_AVAILABLE = True
    logger.info("✅ Prometheus client loaded successfully")
except ImportError:
    PROMETHEUS_AVAILABLE = False
    logger.warning("⚠️ prometheus_client not installed - metrics will be disabled. Install with: pip install prometheus-client")

# Only create metrics if prometheus_client is available
if PROMETHEUS_AVAILABLE:
    # ========== API Metrics ==========
    api_requests_total = Counter(
        'wakulima_api_requests_total',
        'Total number of API requests',
        ['method', 'endpoint', 'status']
    )

    api_request_duration_seconds = Histogram(
        'wakulima_api_request_duration_seconds',
        'API request duration in seconds',
        ['method', 'endpoint'],
        buckets=[0.01, 0.05, 0.1, 0.5, 1.0, 2.0, 5.0, 10.0, 30.0, 60.0]
    )

    api_active_requests = Gauge(
        'wakulima_api_active_requests',
        'Number of currently active requests'
    )

    api_errors_total = Counter(
        'wakulima_api_errors_total',
        'Total number of API errors',
        ['endpoint', 'error_type']
    )

    # ========== Payment Metrics ==========
    mpesa_payment_total = Counter(
        'wakulima_mpesa_payments_total',
        'Total M-Pesa payments',
        ['status']  # success, failed, cancelled
    )

    paypal_payment_total = Counter(
        'wakulima_paypal_payments_total',
        'Total PayPal payments',
        ['status']  # success, failed, cancelled
    )

    payment_amount_total = Counter(
        'wakulima_payment_amount_total',
        'Total payment amount',
        ['gateway']  # mpesa, paypal
    )

    mpesa_callback_total = Counter(
        'wakulima_mpesa_callbacks_total',
        'Total M-Pesa callbacks received',
        ['result_code']
    )

    # ========== Order Metrics ==========
    orders_created_total = Counter(
        'wakulima_orders_created_total',
        'Total orders created',
        ['status']
    )

    order_items_total = Counter(
        'wakulima_order_items_total',
        'Total order items sold'
    )

    order_value_total = Counter(
        'wakulima_order_value_total',
        'Total order value'
    )

    # ========== User Metrics ==========
    users_registered_total = Counter(
        'wakulima_users_registered_total',
        'Total users registered',
        ['role']  # customer, farmer
    )

    active_users = Gauge(
        'wakulima_active_users',
        'Number of active users (last 30 days)'
    )

    users_logged_in_total = Counter(
        'wakulima_users_logged_in_total',
        'Total user logins'
    )

    # ========== Product Metrics ==========
    products_created_total = Counter(
        'wakulima_products_created_total',
        'Total products created'
    )

    low_stock_alerts_total = Counter(
        'wakulima_low_stock_alerts_total',
        'Total low stock alerts triggered'
    )

    # ========== System Metrics ==========
    system_cpu_usage = Gauge(
        'wakulima_system_cpu_usage',
        'CPU usage percentage'
    )

    system_memory_usage = Gauge(
        'wakulima_system_memory_usage',
        'Memory usage percentage'
    )

    system_disk_usage = Gauge(
        'wakulima_system_disk_usage',
        'Disk usage percentage'
    )

    system_uptime = Info(
        'wakulima_system_uptime',
        'System uptime information'
    )

    # ========== Cache Metrics ==========
    cache_hits_total = Counter(
        'wakulima_cache_hits_total',
        'Total cache hits'
    )

    cache_misses_total = Counter(
        'wakulima_cache_misses_total',
        'Total cache misses'
    )

    # ========== Database Metrics ==========
    db_connection_pool_size = Gauge(
        'wakulima_db_connection_pool_size',
        'Database connection pool size'
    )

    db_query_duration = Histogram(
        'wakulima_db_query_duration_seconds',
        'Database query duration in seconds',
        buckets=[0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1.0]
    )

    # ========== Circuit Breaker Metrics ==========
    circuit_breaker_open_total = Counter(
        'wakulima_circuit_breaker_open_total',
        'Total circuit breaker openings',
        ['service']
    )

    circuit_breaker_closed_total = Counter(
        'wakulima_circuit_breaker_closed_total',
        'Total circuit breaker closures',
        ['service']
    )

    logger.info("✅ All Prometheus metrics registered successfully")

else:
    # Create dummy metrics when prometheus_client is not available
    class DummyMetric:
        """Dummy metric class that does nothing - prevents crashes when prometheus_client is missing"""
        def __init__(self, *args, **kwargs):
            pass

        def inc(self, *args, **kwargs):
            pass

        def dec(self, *args, **kwargs):
            pass

        def set(self, *args, **kwargs):
            pass

        def observe(self, *args, **kwargs):
            pass

        def labels(self, *args, **kwargs):
            return self

        def _value(self):
            class DummyValue:
                def get(self):
                    return 0
            return DummyValue()

        def info(self, *args, **kwargs):
            pass

    # Assign dummy metrics to all metric variables
    api_requests_total = DummyMetric()
    api_request_duration_seconds = DummyMetric()
    api_active_requests = DummyMetric()
    api_errors_total = DummyMetric()
    mpesa_payment_total = DummyMetric()
    paypal_payment_total = DummyMetric()
    payment_amount_total = DummyMetric()
    mpesa_callback_total = DummyMetric()
    orders_created_total = DummyMetric()
    order_items_total = DummyMetric()
    order_value_total = DummyMetric()
    users_registered_total = DummyMetric()
    active_users = DummyMetric()
    users_logged_in_total = DummyMetric()
    products_created_total = DummyMetric()
    low_stock_alerts_total = DummyMetric()
    system_cpu_usage = DummyMetric()
    system_memory_usage = DummyMetric()
    system_disk_usage = DummyMetric()
    system_uptime = DummyMetric()
    cache_hits_total = DummyMetric()
    cache_misses_total = DummyMetric()
    db_connection_pool_size = DummyMetric()
    db_query_duration = DummyMetric()
    circuit_breaker_open_total = DummyMetric()
    circuit_breaker_closed_total = DummyMetric()

    logger.info("ℹ️ Using dummy metrics (prometheus_client not installed)")


def update_system_metrics():
    """
    Update system metrics periodically.
    This function safely handles missing psutil.
    """
    if not PROMETHEUS_AVAILABLE:
        return

    try:
        import psutil

        # CPU usage
        system_cpu_usage.set(psutil.cpu_percent(interval=1))

        # Memory usage
        memory = psutil.virtual_memory()
        system_memory_usage.set(memory.percent)

        # Disk usage
        disk = psutil.disk_usage('/')
        system_disk_usage.set(disk.percent)

        # Uptime information
        uptime_seconds = time.time() - psutil.boot_time()
        days = int(uptime_seconds // 86400)
        hours = int((uptime_seconds % 86400) // 3600)
        minutes = int((uptime_seconds % 3600) // 60)
        system_uptime.info({
            'uptime': f'{days}d {hours}h {minutes}m',
            'boot_time': time.ctime(psutil.boot_time()),
            'uptime_seconds': str(int(uptime_seconds))
        })

    except ImportError:
        logger.warning("⚠️ psutil not installed - system metrics unavailable. Install with: pip install psutil")
    except Exception as e:
        logger.error(f"❌ Failed to update system metrics: {str(e)}")


@csrf_exempt
@require_http_methods(["GET"])
def metrics(request):
    """
    Prometheus metrics endpoint.
    Returns metrics in Prometheus format or helpful error message.
    """
    if not PROMETHEUS_AVAILABLE:
        return HttpResponse(
            "# Prometheus client not installed\n"
            "# Please install: pip install prometheus-client\n"
            "# Metrics will be available once installed.\n",
            content_type='text/plain',
            status=503  # Service Unavailable
        )

    try:
        # Update metrics before serving
        update_system_metrics()

        # Return metrics in Prometheus format
        return HttpResponse(generate_latest(), content_type=CONTENT_TYPE_LATEST)

    except Exception as e:
        logger.error(f"❌ Failed to generate metrics: {str(e)}")
        return HttpResponse(
            f"# Error generating metrics: {str(e)}\n",
            content_type='text/plain',
            status=500
        )


@csrf_exempt
@require_http_methods(["GET"])
def dashboard_metrics(request):
    """
    JSON metrics endpoint for dashboards (Grafana friendly).
    Returns metrics in JSON format for easy integration.
    """
    if not PROMETHEUS_AVAILABLE:
        return JsonResponse({
            'error': 'Prometheus client not installed',
            'message': 'Please install prometheus-client to enable metrics',
            'metrics': {}
        }, status=503)

    try:
        update_system_metrics()

        # Helper function to safely get metric values
        def get_metric_value(metric, label=None, label_value=None):
            try:
                if label and label_value:
                    return metric.labels(**{label: label_value})._value.get() if hasattr(metric, 'labels') else 0
                return metric._value.get() if hasattr(metric, '_value') else 0
            except Exception:
                return 0

        # Aggregate metrics from counters
        metrics_data = {
            'requests': {
                'total': get_metric_value(api_requests_total),
                'by_method': {
                    'GET': get_metric_value(api_requests_total, 'method', 'GET'),
                    'POST': get_metric_value(api_requests_total, 'method', 'POST'),
                    'PUT': get_metric_value(api_requests_total, 'method', 'PUT'),
                    'DELETE': get_metric_value(api_requests_total, 'method', 'DELETE'),
                },
                'by_status': {
                    '2xx': get_metric_value(api_requests_total, 'status', '200'),
                    '4xx': get_metric_value(api_requests_total, 'status', '400'),
                    '5xx': get_metric_value(api_requests_total, 'status', '500'),
                }
            },
            'active_requests': get_metric_value(api_active_requests),
            'payments': {
                'mpesa': {
                    'total': get_metric_value(mpesa_payment_total),
                    'success': get_metric_value(mpesa_payment_total, 'status', 'success'),
                    'failed': get_metric_value(mpesa_payment_total, 'status', 'failed'),
                    'cancelled': get_metric_value(mpesa_payment_total, 'status', 'cancelled'),
                },
                'paypal': {
                    'total': get_metric_value(paypal_payment_total),
                    'success': get_metric_value(paypal_payment_total, 'status', 'success'),
                    'failed': get_metric_value(paypal_payment_total, 'status', 'failed'),
                    'cancelled': get_metric_value(paypal_payment_total, 'status', 'cancelled'),
                },
                'total_amount': {
                    'mpesa': get_metric_value(payment_amount_total, 'gateway', 'mpesa'),
                    'paypal': get_metric_value(payment_amount_total, 'gateway', 'paypal'),
                }
            },
            'orders': {
                'total': get_metric_value(orders_created_total),
                'items_sold': get_metric_value(order_items_total),
                'total_value': get_metric_value(order_value_total),
            },
            'users': {
                'registered': {
                    'total': get_metric_value(users_registered_total),
                    'customers': get_metric_value(users_registered_total, 'role', 'customer'),
                    'farmers': get_metric_value(users_registered_total, 'role', 'farmer'),
                },
                'logins': get_metric_value(users_logged_in_total),
                'active': get_metric_value(active_users),
            },
            'products': {
                'total': get_metric_value(products_created_total),
                'low_stock_alerts': get_metric_value(low_stock_alerts_total),
            },
            'system': {
                'cpu': get_metric_value(system_cpu_usage),
                'memory': get_metric_value(system_memory_usage),
                'disk': get_metric_value(system_disk_usage),
            },
            'cache': {
                'hits': get_metric_value(cache_hits_total),
                'misses': get_metric_value(cache_misses_total),
            },
            'circuit_breaker': {
                'open': {
                    'mpesa': get_metric_value(circuit_breaker_open_total, 'service', 'mpesa'),
                    'paypal': get_metric_value(circuit_breaker_open_total, 'service', 'paypal'),
                },
                'closed': {
                    'mpesa': get_metric_value(circuit_breaker_closed_total, 'service', 'mpesa'),
                    'paypal': get_metric_value(circuit_breaker_closed_total, 'service', 'paypal'),
                }
            },
            'timestamp': time.time(),
            'prometheus_available': True,
        }

        return JsonResponse(metrics_data)

    except Exception as e:
        logger.error(f"❌ Failed to generate dashboard metrics: {str(e)}")
        return JsonResponse({
            'error': 'Failed to generate metrics',
            'message': str(e),
            'metrics': {}
        }, status=500)


@csrf_exempt
@require_http_methods(["GET"])
def health_metrics(request):
    """
    Lightweight health metrics endpoint for quick status checks.
    Returns minimal metrics for health monitoring.
    """
    if not PROMETHEUS_AVAILABLE:
        return JsonResponse({
            'status': 'degraded',
            'message': 'Prometheus client not installed',
            'metrics': {}
        }, status=503)

    try:
        update_system_metrics()

        # Get only critical metrics
        data = {
            'status': 'healthy',
            'timestamp': time.time(),
            'metrics': {
                'requests_total': api_requests_total._value.get() if hasattr(api_requests_total, '_value') else 0,
                'errors_total': api_errors_total._value.get() if hasattr(api_errors_total, '_value') else 0,
                'active_requests': api_active_requests._value.get() if hasattr(api_active_requests, '_value') else 0,
                'system_cpu': system_cpu_usage._value.get() if hasattr(system_cpu_usage, '_value') else 0,
                'system_memory': system_memory_usage._value.get() if hasattr(system_memory_usage, '_value') else 0,
                'mpesa_payments': mpesa_payment_total._value.get() if hasattr(mpesa_payment_total, '_value') else 0,
                'paypal_payments': paypal_payment_total._value.get() if hasattr(paypal_payment_total, '_value') else 0,
            }
        }

        return JsonResponse(data)

    except Exception as e:
        return JsonResponse({
            'status': 'error',
            'message': str(e),
        }, status=500)
