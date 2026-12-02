import logging
from django.apps import AppConfig

logger = logging.getLogger(__name__)


class MonitoringConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'monitoring'
    verbose_name = 'Monitoring & Observability'

    def ready(self):
        """
        Initialize monitoring on startup.

        This method is called when Django starts. We import all monitoring
        modules to ensure:
        - Health check views are registered
        - Prometheus metrics are initialized
        - Middleware is registered
        - Decorators are available
        """
        try:
            # Import health checks to register endpoints
            import monitoring.health  # noqa: F401

            # Import metrics to initialize Prometheus metrics
            import monitoring.metrics  # noqa: F401

            # Import middleware to ensure it's registered
            import monitoring.middleware  # noqa: F401

            # Import decorators for availability
            import monitoring.decorators  # noqa: F401

            logger.info("✅ Monitoring system initialized successfully")
            logger.info("   - Health checks: /health/, /health/readiness/, /health/live/")
            logger.info("   - Metrics: /metrics/, /metrics/dashboard/")
            logger.info("   - Circuit breaker: Active")
            logger.info("   - Request monitoring: Active")

        except ImportError as e:
            logger.error(f"❌ Failed to initialize monitoring: {e}")
        except Exception as e:
            logger.error(f"❌ Unexpected error during monitoring initialization: {e}")
