import functools
import time
import logging
import sentry_sdk
from django.core.cache import cache
from django.conf import settings
from .metrics import (
    api_request_duration_seconds,
    api_errors_total,
    circuit_breaker_open_total,
    mpesa_payment_total,
    paypal_payment_total,
    orders_created_total
)

logger = logging.getLogger(__name__)


def monitor_performance(endpoint_name):
    """
    Decorator to monitor view performance with Sentry integration
    """
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            start_time = time.time()
            request = args[0] if args and hasattr(args[0], 'method') else None

            # Add Sentry context
            with sentry_sdk.push_scope() as scope:
                scope.set_tag("endpoint", endpoint_name)
                scope.set_tag("operation", "performance")

                try:
                    result = func(*args, **kwargs)
                    duration = time.time() - start_time

                    # Record duration in Prometheus
                    api_request_duration_seconds.labels(
                        method=request.method if request else 'GET',
                        endpoint=endpoint_name
                    ).observe(duration)

                    # Add performance context to Sentry
                    scope.set_tag("duration_ms", int(duration * 1000))
                    if duration > 2.0:  # Slow request > 2 seconds
                        scope.set_tag("performance", "slow")
                        sentry_sdk.capture_message(
                            f"Slow request: {endpoint_name} took {duration:.2f}s",
                            level="warning"
                        )

                    return result

                except Exception as e:
                    # Record error
                    api_errors_total.labels(
                        endpoint=endpoint_name,
                        error_type='view_exception'
                    ).inc()

                    # Add error context to Sentry
                    scope.set_tag("error_type", type(e).__name__)
                    sentry_sdk.capture_exception(e)
                    raise

        return wrapper
    return decorator


def circuit_breaker(service_name, failure_threshold=None, timeout=None):
    """
    Circuit breaker decorator with Sentry integration

    Args:
        service_name: Name of the service to protect
        failure_threshold: Number of failures before opening circuit
        timeout: Seconds to keep circuit open
    """
    if failure_threshold is None:
        failure_threshold = getattr(settings, 'CIRCUIT_BREAKER_FAILURE_THRESHOLD', 5)
    if timeout is None:
        timeout = getattr(settings, 'CIRCUIT_BREAKER_OPEN_TIMEOUT', 30)

    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            cache_key = f'circuit_breaker_{service_name}'
            failure_key = f'circuit_breaker_{service_name}_failures'

            # Check if circuit is open
            if cache.get(cache_key) == 'open':
                circuit_breaker_open_total.labels(service=service_name).inc()

                # Send to Sentry
                with sentry_sdk.push_scope() as scope:
                    scope.set_tag("circuit_breaker", service_name)
                    scope.set_tag("state", "open")
                    scope.set_level("warning")
                    sentry_sdk.capture_message(
                        f"Circuit breaker is OPEN for {service_name}",
                        level="warning"
                    )

                from rest_framework.response import Response
                from rest_framework import status
                return Response(
                    {'error': f'Service {service_name} is temporarily unavailable'},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE
                )

            try:
                result = func(*args, **kwargs)

                # Success - reset failures
                cache.delete(failure_key)
                if cache.get(cache_key) == 'open':
                    cache.set(cache_key, 'closed')
                    logger.info(f"Circuit breaker closed for {service_name}")

                    # Send to Sentry
                    with sentry_sdk.push_scope() as scope:
                        scope.set_tag("circuit_breaker", service_name)
                        scope.set_tag("state", "closed")
                        sentry_sdk.capture_message(
                            f"Circuit breaker CLOSED for {service_name}",
                            level="info"
                        )

                return result

            except Exception as e:
                # Increment failures
                failures = cache.get(failure_key, 0) + 1
                cache.set(failure_key, failures, timeout=60)

                # Open circuit if threshold reached
                if failures >= failure_threshold:
                    cache.set(cache_key, 'open', timeout=timeout)
                    logger.warning(f"Circuit breaker opened for {service_name} after {failures} failures")

                    # Send to Sentry
                    with sentry_sdk.push_scope() as scope:
                        scope.set_tag("circuit_breaker", service_name)
                        scope.set_tag("state", "opened")
                        scope.set_tag("failures", str(failures))
                        scope.set_level("error")
                        sentry_sdk.capture_message(
                            f"Circuit breaker OPENED for {service_name} after {failures} failures",
                            level="error"
                        )

                raise

        return wrapper
    return decorator


def track_mpesa_payment(status):
    """
    Decorator to track M-Pesa payment metrics with Sentry
    """
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            with sentry_sdk.push_scope() as scope:
                scope.set_tag("payment_gateway", "mpesa")
                scope.set_tag("payment_status", status)

                try:
                    result = func(*args, **kwargs)

                    # Track payment status
                    mpesa_payment_total.labels(status=status).inc()

                    # Send to Sentry for failed payments
                    if status in ['failed', 'cancelled']:
                        scope.set_level("warning")
                        sentry_sdk.capture_message(
                            f"M-Pesa payment {status}",
                            level="warning"
                        )

                    return result

                except Exception as e:
                    scope.set_level("error")
                    sentry_sdk.capture_exception(e)
                    raise

        return wrapper
    return decorator


def track_paypal_payment(status):
    """
    Decorator to track PayPal payment metrics with Sentry
    """
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            with sentry_sdk.push_scope() as scope:
                scope.set_tag("payment_gateway", "paypal")
                scope.set_tag("payment_status", status)

                try:
                    result = func(*args, **kwargs)

                    # Track payment status
                    paypal_payment_total.labels(status=status).inc()

                    # Send to Sentry for failed payments
                    if status in ['failed', 'cancelled']:
                        scope.set_level("warning")
                        sentry_sdk.capture_message(
                            f"PayPal payment {status}",
                            level="warning"
                        )

                    return result

                except Exception as e:
                    scope.set_level("error")
                    sentry_sdk.capture_exception(e)
                    raise

        return wrapper
    return decorator


def track_order_created(status):
    """
    Decorator to track order creation metrics with Sentry
    """
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            with sentry_sdk.push_scope() as scope:
                scope.set_tag("order_status", status)

                try:
                    result = func(*args, **kwargs)

                    # Track order creation
                    orders_created_total.labels(status=status).inc()

                    return result

                except Exception as e:
                    scope.set_level("error")
                    sentry_sdk.capture_exception(e)
                    raise

        return wrapper
    return decorator
