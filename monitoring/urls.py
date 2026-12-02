from django.http import JsonResponse
from django.urls import path
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods


@csrf_exempt
@require_http_methods(["GET", "HEAD"])
def health_check(request):
    return JsonResponse({"status": "healthy", "service": "Wakulima API"}, status=200)


@csrf_exempt
@require_http_methods(["GET", "HEAD"])
def readiness_check(request):
    return JsonResponse({"status": "ready", "service": "Wakulima API"}, status=200)


@csrf_exempt
@require_http_methods(["GET", "HEAD"])
def live_check(request):
    return JsonResponse({"status": "alive", "service": "Wakulima API"}, status=200)


@csrf_exempt
@require_http_methods(["GET"])
def metrics_view(request):
    return JsonResponse(
        {
            "service": "Wakulima API",
            "status": "healthy",
            "timestamp": "2026-08-10T04:45:00Z",
        },
        status=200,
    )


urlpatterns = [
    path("health/", health_check, name="health_check"),
    path("health/readiness/", readiness_check, name="readiness_check"),
    path("health/live/", live_check, name="live_check"),
    path("metrics/", metrics_view, name="metrics"),
    path("metrics/dashboard/", metrics_view, name="dashboard_metrics"),
    path("metrics/health/", health_check, name="health_metrics"),
]
