import time
import logging
import uuid
import re
import sentry_sdk
from django.utils.deprecation import MiddlewareMixin
from django.core.cache import cache
from django.conf import settings
from .metrics import (
    api_requests_total, api_request_duration_seconds,
    api_active_requests, api_errors_total,
    cache_hits_total, cache_misses_total,
    circuit_breaker_open_total, circuit_breaker_closed_total
)

logger = logging.getLogger(__name__)


class MonitoringMiddleware(MiddlewareMixin):
    """
    Middleware for monitoring all requests with Sentry integration
    """

    def process_request(self, request):
        # Start timing
        request._start_time = time.time()

        # Increment active requests
        api_active_requests.inc()

        # Track cache hits/misses for this request
        request._cache_hits = 0
        request._cache_misses = 0

        # Add request to context for logging
        request._request_id = self._generate_request_id()

        # Add Sentry context
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("request_id", request._request_id)
            scope.set_tag("method", request.method)
            scope.set_tag("endpoint", self._get_endpoint_name(request.path))
            if request.user and request.user.is_authenticated:
                scope.set_tag("user_id", str(request.user.id))
                scope.set_tag("user_email", request.user.email)
                scope.set_user({
                    "id": str(request.user.id),
                    "email": request.user.email,
                    "username": request.user.username if hasattr(request.user, 'username') else None
                })

        # Log request start
        logger.debug(f"Request started: {request.method} {request.path} [ID: {request._request_id}]")

    def process_response(self, request, response):
        # Calculate duration
        if hasattr(request, '_start_time'):
            duration = time.time() - request._start_time
        else:
            duration = 0

        # Get endpoint name (truncate IDs for metrics)
        endpoint = self._get_endpoint_name(request.path)

        # Record request metrics
        api_requests_total.labels(
            method=request.method,
            endpoint=endpoint,
            status=response.status_code
        ).inc()

        api_request_duration_seconds.labels(
            method=request.method,
            endpoint=endpoint
        ).observe(duration)

        # Decrement active requests
        api_active_requests.dec()

        # Record errors
        if response.status_code >= 400:
            error_type = 'client_error' if response.status_code < 500 else 'server_error'
            api_errors_total.labels(
                endpoint=endpoint,
                error_type=error_type
            ).inc()

            # Send to Sentry for server errors
            if response.status_code >= 500:
                with sentry_sdk.push_scope() as scope:
                    scope.set_tag("endpoint", endpoint)
                    scope.set_tag("status_code", str(response.status_code))
                    scope.set_tag("method", request.method)
                    scope.set_level("error")
                    sentry_sdk.capture_message(
                        f"Server error {response.status_code} at {endpoint}",
                        level="error"
                    )

        # Log request completion
        if hasattr(request, '_request_id'):
            log_level = logging.ERROR if response.status_code >= 500 else logging.INFO
            logger.log(
                log_level,
                f"Request completed: {request.method} {request.path} "
                f"[ID: {request._request_id}] "
                f"Status: {response.status_code} "
                f"Duration: {duration:.3f}s"
            )

        return response

    def process_exception(self, request, exception):
        """Handle exceptions for monitoring with Sentry"""
        endpoint = self._get_endpoint_name(request.path)

        api_errors_total.labels(
            endpoint=endpoint,
            error_type='exception'
        ).inc()

        # Send to Sentry with context
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("endpoint", endpoint)
            scope.set_tag("method", request.method)
            scope.set_tag("request_id", getattr(request, '_request_id', 'unknown'))
            if request.user and request.user.is_authenticated:
                scope.set_tag("user_id", str(request.user.id))
            scope.set_level("error")
            sentry_sdk.capture_exception(exception)

        logger.error(
            f"Request exception: {request.method} {request.path} "
            f"Error: {str(exception)}"
        )

        # Don't suppress the exception
        return None

    def _generate_request_id(self):
        """Generate unique request ID"""
        return str(uuid.uuid4())[:8]

    def _get_endpoint_name(self, path):
        """Get endpoint name for metrics (truncate IDs)"""
        # Remove IDs from paths for metrics aggregation
        patterns = [
            (r'/api/v1/[a-z]+/\d+', '/api/v1/{id}'),
            (r'/api/v1/[a-z]+/[\w-]+', '/api/v1/{uuid}'),
            (r'/products/\d+/images/\d+', '/products/{id}/images/{id}'),
            (r'/orders/\d+/', '/orders/{id}/'),
            (r'/payments/\d+/', '/payments/{id}/'),
        ]

        for pattern, replacement in patterns:
            if re.search(pattern, path):
                return re.sub(pattern, replacement, path)

        return path


class CircuitBreakerMiddleware(MiddlewareMixin):
    """
    Circuit breaker middleware for external service protection with Sentry
    """

    def process_request(self, request):
        # Check if this is a payment request that might need circuit breaker
        if '/payments/' in request.path:
            service = self._get_service_name(request.path)

            # Check circuit breaker state
            cache_key = f'circuit_breaker_{service}'
            state = cache.get(cache_key, 'closed')

            if state == 'open':
                # Circuit is open - return error without calling service
                circuit_breaker_open_total.labels(service=service).inc()

                # Send to Sentry
                with sentry_sdk.push_scope() as scope:
                    scope.set_tag("circuit_breaker", service)
                    scope.set_tag("state", "open")
                    scope.set_level("warning")
                    sentry_sdk.capture_message(
                        f"Circuit breaker BLOCKED request to {service}",
                        level="warning"
                    )

                from django.http import JsonResponse
                return JsonResponse({
                    'error': f'Service {service} is currently unavailable. Please try again later.'
                }, status=503)

            # Store service name for response handling
            request._service_name = service

    def process_response(self, request, response):
        # If this was a payment request, track failures
        if hasattr(request, '_service_name'):
            service = request._service_name
            cache_key = f'circuit_breaker_{service}'
            failure_key = f'circuit_breaker_{service}_failures'

            if response.status_code >= 500:
                # Increment failure count
                failures = cache.get(failure_key, 0) + 1
                cache.set(failure_key, failures, timeout=60)  # 1 minute window

                # If too many failures, open circuit
                failure_threshold = getattr(settings, 'CIRCUIT_BREAKER_FAILURE_THRESHOLD', 5)
                if failures >= failure_threshold:
                    timeout = getattr(settings, 'CIRCUIT_BREAKER_OPEN_TIMEOUT', 30)
                    cache.set(cache_key, 'open', timeout=timeout)
                    circuit_breaker_open_total.labels(service=service).inc()
                    logger.warning(f"Circuit breaker opened for {service}")

                    # Send to Sentry
                    with sentry_sdk.push_scope() as scope:
                        scope.set_tag("circuit_breaker", service)
                        scope.set_tag("state", "opened")
                        scope.set_tag("failures", str(failures))
                        scope.set_level("error")
                        sentry_sdk.capture_message(
                            f"Circuit breaker OPENED for {service} after {failures} failures",
                            level="error"
                        )
            else:
                # Success - reset failures
                cache.delete(failure_key)

                # Check if circuit was open and should close
                if cache.get(cache_key) == 'open':
                    cache.set(cache_key, 'closed')
                    circuit_breaker_closed_total.labels(service=service).inc()
                    logger.info(f"Circuit breaker closed for {service}")

                    # Send to Sentry
                    with sentry_sdk.push_scope() as scope:
                        scope.set_tag("circuit_breaker", service)
                        scope.set_tag("state", "closed")
                        sentry_sdk.capture_message(
                            f"Circuit breaker CLOSED for {service}",
                            level="info"
                        )

        return response

    def _get_service_name(self, path):
        """Get service name from path"""
        if '/mpesa/' in path:
            return 'mpesa'
        elif '/paypal/' in path:
            return 'paypal'
        elif '/mpesa/callback/' in path:
            return 'mpesa-callback'
        return 'payment-service'


class CacheMonitorMiddleware(MiddlewareMixin):
    """Monitor cache performance"""

    def process_request(self, request):
        # Initialize cache counters
        request._cache_hits = 0
        request._cache_misses = 0

    def process_response(self, request, response):
        # Track cache performance
        if hasattr(request, '_cache_hits'):
            cache_hits_total.inc(request._cache_hits)
        if hasattr(request, '_cache_misses'):
            cache_misses_total.inc(request._cache_misses)

        return response
