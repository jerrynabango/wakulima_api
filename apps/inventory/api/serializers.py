from rest_framework import serializers

from apps.inventory.models import (
    Inventory,
    InventoryMovement,  # Changed from StockMovement
    StockAlert,
    StockReservation,  # Changed from InventoryReservation
)
from apps.products.api.serializers import ProductListSerializer


class InventorySerializer(serializers.ModelSerializer):
    """Main inventory serializer"""

    product_detail = ProductListSerializer(source="product", read_only=True)
    available_quantity = serializers.DecimalField(
        max_digits=10, decimal_places=2, read_only=True
    )
    is_low_stock = serializers.BooleanField(read_only=True)
    needs_reorder = serializers.BooleanField(read_only=True)

    class Meta:
        model = Inventory
        fields = (
            "id",
            "product",
            "product_detail",
            "quantity",
            "reserved_quantity",
            "available_quantity",
            "minimum_stock",
            "maximum_stock",
            "reorder_point",
            "reorder_quantity",
            "status",
            "is_low_stock",
            "needs_reorder",
            "warehouse_location",
            "shelf_number",
            "last_updated",
            "last_restocked",
            "created_at",
        )
        read_only_fields = ("id", "status", "last_updated", "created_at")


class InventoryMovementSerializer(serializers.ModelSerializer):
    """Inventory movement serializer"""

    user_name = serializers.CharField(source="user.full_name", read_only=True)
    product_name = serializers.CharField(
        source="inventory.product.name", read_only=True
    )

    class Meta:
        model = InventoryMovement  # Changed from StockMovement
        fields = (
            "id",
            "inventory",
            "product_name",
            "movement_type",
            "quantity",
            "previous_quantity",
            "new_quantity",
            "reason",
            "reference_id",
            "user",
            "user_name",
            "created_at",
        )
        read_only_fields = ("id", "created_at")


class StockAlertSerializer(serializers.ModelSerializer):
    """Stock alert serializer"""

    product_name = serializers.CharField(
        source="inventory.product.name", read_only=True
    )

    class Meta:
        model = StockAlert
        fields = (
            "id",
            "inventory",
            "product_name",
            "alert_type",
            "severity",
            "message",
            "is_resolved",
            "resolved_at",
            "created_at",
        )
        read_only_fields = ("id", "created_at")


class StockReservationSerializer(serializers.ModelSerializer):
    """Stock reservation serializer"""

    product_name = serializers.CharField(
        source="inventory.product.name", read_only=True
    )
    user_name = serializers.CharField(source="user.full_name", read_only=True)
    is_expired = serializers.BooleanField(read_only=True)

    class Meta:
        model = StockReservation  # Changed from InventoryReservation
        fields = (
            "id",
            "inventory",
            "product_name",
            "user",
            "user_name",
            "quantity",
            "order_id",
            "status",
            "is_expired",
            "expires_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")


class UpdateStockSerializer(serializers.Serializer):
    """Serializer for updating stock"""

    quantity = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=True
    )
    reason = serializers.CharField(required=False, allow_blank=True)


class BulkUpdateStockSerializer(serializers.Serializer):
    """Serializer for bulk stock updates"""

    updates = serializers.ListField(
        child=serializers.DictField(), required=True
    )


class StockAdjustmentSerializer(serializers.Serializer):
    """Serializer for stock adjustment"""

    quantity = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=True
    )
    reason = serializers.CharField(required=True)
    adjustment_type = serializers.ChoiceField(
        choices=["add", "subtract"], required=True
    )


class StockTransferSerializer(serializers.Serializer):
    """Serializer for transferring stock between locations"""

    from_inventory_id = serializers.UUIDField(required=True)
    to_inventory_id = serializers.UUIDField(required=True)
    quantity = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=True
    )
    reason = serializers.CharField(required=False, allow_blank=True)


class StockReservationCreateSerializer(serializers.Serializer):
    """Serializer for creating a stock reservation"""

    inventory_id = serializers.UUIDField(required=True)
    quantity = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=True,
        min_value=0.01
    )
    order_id = serializers.CharField(required=False, allow_blank=True)


class StockReservationUpdateSerializer(serializers.Serializer):
    """Serializer for updating a stock reservation"""

    status = serializers.ChoiceField(
        choices=['active', 'fulfilled', 'cancelled'], required=True
    )


class InventoryFilterSerializer(serializers.Serializer):
    """Serializer for inventory filtering"""

    product = serializers.UUIDField(required=False)
    status = serializers.ChoiceField(
        choices=['in_stock', 'low_stock', 'out_of_stock', 'discontinued'],
        required=False
    )
    min_quantity = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False
    )
    max_quantity = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False
    )
    warehouse_location = serializers.CharField(required=False)
    is_low_stock = serializers.BooleanField(required=False)
    needs_reorder = serializers.BooleanField(required=False)
