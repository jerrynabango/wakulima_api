from django.urls import path

from apps.inventory.api.views import (
    BulkUpdateStockView,
    CreateStockReservationView,
    InventoryDetailView,
    InventoryListView,
    ResolveStockAlertView,
    StockAdjustmentView,
    StockAlertListView,
    StockAnalyticsView,
    StockMovementByInventoryView,
    StockMovementListView,
    StockReservationListView,
    UpdateStockReservationView,
    UpdateStockView,
)

urlpatterns = [
    # Inventory management
    path("inventory/", InventoryListView.as_view(), name="inventory-list"),
    path(
        "inventory/<uuid:inventory_id>/",
        InventoryDetailView.as_view(),
        name="inventory-detail",
    ),
    path(
        "inventory/<uuid:inventory_id>/update-stock/",
        UpdateStockView.as_view(),
        name="update-stock",
    ),
    path(
        "inventory/<uuid:inventory_id>/adjust-stock/",
        StockAdjustmentView.as_view(),
        name="adjust-stock",
    ),
    # Bulk operations
    path(
        "inventory/bulk-update/",
        BulkUpdateStockView.as_view(),
        name="bulk-update-stock",
    ),
    # Analytics
    path(
        "inventory/analytics/",
        StockAnalyticsView.as_view(),
        name="stock-analytics",
    ),
    # History and alerts
    path(
        "inventory/movements/",
        StockMovementListView.as_view(),
        name="stock-movements",
    ),
    path(
        "inventory/movements/<uuid:inventory_id>/",
        StockMovementByInventoryView.as_view(),
        name="stock-movements-by-inventory",
    ),
    path(
        "inventory/alerts/",
        StockAlertListView.as_view(),
        name="stock-alerts",
    ),
    path(
        "inventory/alerts/<uuid:alert_id>/resolve/",
        ResolveStockAlertView.as_view(),
        name="resolve-alert",
    ),
    # Reservations
    path(
        "inventory/reservations/",
        StockReservationListView.as_view(),
        name="stock-reservations",
    ),
    path(
        "inventory/reservations/create/",
        CreateStockReservationView.as_view(),
        name="create-reservation",
    ),
    path(
        "inventory/reservations/<uuid:reservation_id>/update/",
        UpdateStockReservationView.as_view(),
        name="update-reservation",
    ),
]
