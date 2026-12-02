from django.contrib import admin

from apps.inventory.models import (
    Inventory,
    InventoryMovement,  # Changed from StockMovement
    StockAlert,
    StockReservation,   # Changed from InventoryReservation
)


@admin.register(Inventory)
class InventoryAdmin(admin.ModelAdmin):
    list_display = (
        "product",
        "quantity",
        "reserved_quantity",
        "available_quantity",
        "status",
        "last_updated",
    )
    list_filter = ("status", "last_updated")
    search_fields = ("product__name", "product__farmer__email")
    readonly_fields = ("id", "created_at", "last_updated")

    fieldsets = (
        ("Product Information", {"fields": ("product",)}),
        (
            "Stock Levels",
            {
                "fields": (
                    "quantity",
                    "reserved_quantity",
                    "minimum_stock",
                    "maximum_stock",
                )
            },
        ),
        (
            "Reorder Settings",
            {"fields": ("reorder_point", "reorder_quantity")},
        ),
        (
            "Status",
            {"fields": ("status", "warehouse_location", "shelf_number")},
        ),
        (
            "Timestamps",
            {"fields": ("last_updated", "last_restocked", "created_at")},
        ),
    )

    def available_quantity(self, obj):
        return obj.available_quantity

    available_quantity.short_description = "Available"


@admin.register(InventoryMovement)  # Changed from StockMovement
class InventoryMovementAdmin(admin.ModelAdmin):
    list_display = (
        "inventory",
        "movement_type",
        "quantity",
        "user",
        "created_at",
    )
    list_filter = ("movement_type", "created_at")
    search_fields = ("inventory__product__name", "reason", "reference_id")
    readonly_fields = ("id", "created_at")

    fieldsets = (
        ("Inventory Information", {"fields": ("inventory", "user")}),
        (
            "Movement Details",
            {
                "fields": (
                    "movement_type",
                    "quantity",
                    "previous_quantity",
                    "new_quantity",
                )
            },
        ),
        (
            "Additional Information",
            {"fields": ("reason", "reference_id")},
        ),
        ("Timestamps", {"fields": ("created_at",)}),
    )


@admin.register(StockAlert)
class StockAlertAdmin(admin.ModelAdmin):
    list_display = (
        "inventory",
        "alert_type",
        "severity",
        "is_resolved",
        "created_at",
    )
    list_filter = ("alert_type", "severity", "is_resolved", "created_at")
    search_fields = ("inventory__product__name", "message")
    readonly_fields = ("id", "created_at")

    fieldsets = (
        ("Alert Information", {"fields": ("inventory", "alert_type", "severity")}),
        ("Message", {"fields": ("message",)}),
        (
            "Resolution",
            {"fields": ("is_resolved", "resolved_at")},
        ),
        ("Timestamps", {"fields": ("created_at",)}),
    )

    actions = ["resolve_alerts"]

    def resolve_alerts(self, request, queryset):
        """Bulk resolve selected alerts"""
        updated = queryset.update(is_resolved=True, resolved_at=timezone.now())
        self.message_user(request, f"{updated} alerts resolved successfully.")
    resolve_alerts.short_description = "Resolve selected alerts"


@admin.register(StockReservation)  # Changed from InventoryReservation
class StockReservationAdmin(admin.ModelAdmin):
    list_display = (
        "inventory",
        "order_id",
        "quantity",
        "status",
        "user",
        "expires_at",
        "is_expired",
    )
    list_filter = ("status", "created_at", "expires_at")
    search_fields = ("order_id", "inventory__product__name", "user__email")
    readonly_fields = ("id", "created_at", "updated_at")

    fieldsets = (
        ("Reservation Information", {"fields": ("inventory", "user", "order_id")}),
        (
            "Quantity",
            {"fields": ("quantity",)},
        ),
        (
            "Status",
            {"fields": ("status", "expires_at")},
        ),
        ("Timestamps", {"fields": ("created_at", "updated_at")}),
    )

    def is_expired(self, obj):
        """Check if reservation is expired"""
        return obj.is_expired()
    is_expired.boolean = True
    is_expired.short_description = "Expired"

    actions = ["cancel_reservations", "fulfill_reservations"]

    def cancel_reservations(self, request, queryset):
        """Bulk cancel selected reservations"""
        updated = queryset.update(status=StockReservation.Status.CANCELLED)
        self.message_user(request, f"{updated} reservations cancelled successfully.")
    cancel_reservations.short_description = "Cancel selected reservations"

    def fulfill_reservations(self, request, queryset):
        """Bulk fulfill selected reservations"""
        updated = queryset.update(status=StockReservation.Status.FULFILLED)
        self.message_user(request, f"{updated} reservations fulfilled successfully.")
    fulfill_reservations.short_description = "Fulfill selected reservations"


# Custom admin action to check and update all inventory statuses
@admin.action(description="Update stock status for selected inventories")
def update_stock_status(modeladmin, request, queryset):
    """Update stock status for selected inventories"""
    for inventory in queryset:
        inventory.update_stock_status()
    modeladmin.message_user(
        request,
        f"Stock status updated for {queryset.count()} inventories."
    )


# Add the action to InventoryAdmin
InventoryAdmin.actions = [update_stock_status]
