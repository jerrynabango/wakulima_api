import logging

from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import (
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework import generics, permissions, status
from rest_framework.response import Response

from apps.inventory.api.filters import InventoryFilter
from apps.inventory.api.serializers import (
    BulkUpdateStockSerializer,
    InventoryMovementSerializer,
    InventorySerializer,
    StockAdjustmentSerializer,
    StockAlertSerializer,
    StockReservationCreateSerializer,
    StockReservationSerializer,
    StockReservationUpdateSerializer,
    UpdateStockSerializer,
)
from apps.inventory.models import (
    Inventory,
    InventoryMovement,
    StockAlert,
    StockReservation,
)
from apps.inventory.services import (
    InventoryAnalyticsService,
    InventoryService,
    StockReservationService,
)

logger = logging.getLogger(__name__)


# ========== Helper function for Swagger ==========
def is_swagger_request(view):
    """Check if the request is for Swagger schema generation"""
    return getattr(view, "swagger_fake_view", False)


# ========== Inventory Views ==========
@extend_schema_view(
    get=extend_schema(
        tags=["Inventory"],
        description="List all inventory items with filtering",
        responses={200: InventorySerializer(many=True)},
    )
)
class InventoryListView(generics.ListAPIView):
    """List all inventory items (admin/farmer)"""

    serializer_class = InventorySerializer
    permission_classes = [permissions.IsAuthenticated]
    filterset_class = InventoryFilter
    search_fields = ["product__name", "warehouse_location"]
    ordering_fields = ["quantity", "minimum_stock", "created_at", "last_updated"]

    def get_queryset(self):
        if is_swagger_request(self):
            return Inventory.objects.none()

        user = self.request.user
        if user.is_admin_user:
            return Inventory.objects.all().select_related("product", "product__farmer")
        elif user.is_farmer:
            return Inventory.objects.filter(product__farmer=user).select_related(
                "product", "product__farmer"
            )
        else:
            return Inventory.objects.none()


@extend_schema_view(
    get=extend_schema(
        tags=["Inventory"],
        description="Get inventory details",
        responses={200: InventorySerializer()},
    ),
    put=extend_schema(
        tags=["Inventory"],
        description="Update inventory details",
        request=InventorySerializer,
        responses={200: InventorySerializer()},
    ),
    patch=extend_schema(
        tags=["Inventory"],
        description="Partially update inventory details",
        request=InventorySerializer,
        responses={200: InventorySerializer()},
    ),
)
class InventoryDetailView(generics.RetrieveUpdateAPIView):
    """Get or update a specific inventory item"""

    serializer_class = InventorySerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        if is_swagger_request(self):
            return Inventory.objects.none()

        user = self.request.user
        if user.is_admin_user:
            return Inventory.objects.all().select_related("product", "product__farmer")
        elif user.is_farmer:
            return Inventory.objects.filter(product__farmer=user).select_related(
                "product", "product__farmer"
            )
        else:
            return Inventory.objects.none()

    def perform_update(self, serializer):
        instance = serializer.save()
        instance.update_stock_status()


@extend_schema_view(
    post=extend_schema(
        tags=["Inventory"],
        description="Update stock quantity",
        request=UpdateStockSerializer,
        responses={200: InventorySerializer()},
    )
)
class UpdateStockView(generics.GenericAPIView):
    """Update stock quantity for a specific product"""

    serializer_class = UpdateStockSerializer
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, inventory_id):
        if is_swagger_request(self):
            return Response({"message": "Stock updated (mock)"})

        inventory = get_object_or_404(Inventory, id=inventory_id)

        user = request.user
        if not user.is_admin_user and inventory.product.farmer != user:
            return Response(
                {"error": "You do not have permission to update this stock"},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        quantity = serializer.validated_data["quantity"]
        reason = serializer.validated_data.get("reason", "Manual stock update")

        try:
            result = InventoryService.update_stock(
                inventory.product, user, quantity, reason
            )
            if result["success"]:
                return Response(
                    InventorySerializer(result["inventory"]).data,
                    status=status.HTTP_200_OK,
                )
            else:
                return Response(
                    {"error": result["message"]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        except Exception as e:
            logger.error(f"Error updating stock: {e!s}")
            return Response(
                {"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


@extend_schema_view(
    post=extend_schema(
        tags=["Inventory"],
        description="Add or subtract stock",
        request=StockAdjustmentSerializer,
        responses={200: InventorySerializer()},
    )
)
class StockAdjustmentView(generics.GenericAPIView):
    """Add or subtract stock"""

    serializer_class = StockAdjustmentSerializer
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, inventory_id):
        if is_swagger_request(self):
            return Response({"message": "Stock adjusted (mock)"})

        inventory = get_object_or_404(Inventory, id=inventory_id)

        user = request.user
        if not user.is_admin_user and inventory.product.farmer != user:
            return Response(
                {"error": "You do not have permission to adjust this stock"},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        quantity = serializer.validated_data["quantity"]
        adjustment_type = serializer.validated_data["adjustment_type"]
        reason = serializer.validated_data["reason"]

        try:
            result = InventoryService.adjust_stock(
                inventory.product, user, quantity, adjustment_type, reason
            )
            if result["success"]:
                return Response(
                    InventorySerializer(result["inventory"]).data,
                    status=status.HTTP_200_OK,
                )
            else:
                return Response(
                    {"error": result["message"]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        except Exception as e:
            logger.error(f"Error adjusting stock: {e!s}")
            return Response(
                {"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class _StockMovementBaseView(generics.ListAPIView):
    """Shared logic for stock movement history routes."""

    serializer_class = InventoryMovementSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        if is_swagger_request(self):
            return InventoryMovement.objects.none()

        inventory_id = self.kwargs.get("inventory_id")
        if inventory_id:
            inventory = get_object_or_404(Inventory, id=inventory_id)
            user = self.request.user
            if not user.is_admin_user and inventory.product.farmer != user:
                return InventoryMovement.objects.none()
            return InventoryMovement.objects.filter(inventory=inventory).select_related(
                "user"
            )[:100]

        user = self.request.user
        if user.is_admin_user:
            return InventoryMovement.objects.all().select_related(
                "inventory__product", "user"
            )[:100]
        elif user.is_farmer:
            return InventoryMovement.objects.filter(
                inventory__product__farmer=user
            ).select_related("inventory__product", "user")[:100]
        else:
            return InventoryMovement.objects.none()


@extend_schema_view(
    get=extend_schema(
        tags=["Inventory"],
        description="List all stock movements (admin/farmer)",
        operation_id="inventory_movements_list",
        responses={200: InventoryMovementSerializer(many=True)},
    )
)
class StockMovementListView(_StockMovementBaseView):
    """List stock movements across all inventories."""


@extend_schema_view(
    get=extend_schema(
        tags=["Inventory"],
        description="List stock movements for a specific inventory",
        operation_id="inventory_movements_by_inventory",
        responses={200: InventoryMovementSerializer(many=True)},
    )
)
class StockMovementByInventoryView(_StockMovementBaseView):
    """List stock movements for one inventory."""


@extend_schema_view(
    get=extend_schema(
        tags=["Inventory"],
        description="List stock alerts",
        responses={200: StockAlertSerializer(many=True)},
    )
)
class StockAlertListView(generics.ListAPIView):
    """List stock alerts"""

    serializer_class = StockAlertSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        if is_swagger_request(self):
            return StockAlert.objects.none()

        user = self.request.user
        unresolved_only = (
            self.request.query_params.get("unresolved", "false").lower() == "true"
        )

        queryset = StockAlert.objects.select_related("inventory__product")

        if not user.is_admin_user:
            queryset = queryset.filter(inventory__product__farmer=user)

        if unresolved_only:
            queryset = queryset.filter(is_resolved=False)

        return queryset[:100]


@extend_schema_view(
    post=extend_schema(
        tags=["Inventory"],
        description="Resolve a stock alert",
        request=None,
        responses={200: OpenApiResponse(description="Alert resolved")},
    )
)
class ResolveStockAlertView(generics.GenericAPIView):
    """Resolve a stock alert"""

    permission_classes = [permissions.IsAuthenticated]
    serializer_class = None  # No serializer needed for this endpoint

    def post(self, request, alert_id):
        if is_swagger_request(self):
            return Response({"message": "Alert resolved (mock)"})

        alert = get_object_or_404(StockAlert, id=alert_id)

        user = request.user
        if not user.is_admin_user and alert.inventory.product.farmer != user:
            return Response(
                {"error": "You do not have permission to resolve this alert"},
                status=status.HTTP_403_FORBIDDEN,
            )

        alert.resolve()
        return Response({"message": "Alert resolved successfully"})


@extend_schema_view(
    get=extend_schema(
        tags=["Inventory"],
        description="List stock reservations",
        responses={200: StockReservationSerializer(many=True)},
    )
)
class StockReservationListView(generics.ListAPIView):
    """List stock reservations"""

    serializer_class = StockReservationSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        if is_swagger_request(self):
            return StockReservation.objects.none()

        user = self.request.user
        queryset = StockReservation.objects.select_related("inventory__product", "user")

        if not user.is_admin_user and user.is_farmer:
            queryset = queryset.filter(inventory__product__farmer=user)
        elif not user.is_admin_user:
            queryset = queryset.filter(user=user)

        status_filter = self.request.query_params.get("status")
        if status_filter:
            queryset = queryset.filter(status=status_filter)

        return queryset[:100]


@extend_schema_view(
    post=extend_schema(
        tags=["Inventory"],
        description="Create a stock reservation",
        request=StockReservationCreateSerializer,
        responses={201: StockReservationSerializer()},
    )
)
class CreateStockReservationView(generics.GenericAPIView):
    """Create a stock reservation"""

    serializer_class = StockReservationCreateSerializer
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        if is_swagger_request(self):
            return Response({"message": "Reservation created (mock)"})

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        inventory = get_object_or_404(
            Inventory, id=serializer.validated_data["inventory_id"]
        )

        user = request.user
        if not user.is_admin_user and inventory.product.farmer != user:
            return Response(
                {"error": "You do not have permission to reserve this stock"},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            result = StockReservationService.create_reservation(
                inventory=inventory,
                user=user,
                quantity=serializer.validated_data["quantity"],
                order_id=serializer.validated_data.get("order_id"),
            )
            if result["success"]:
                return Response(
                    StockReservationSerializer(result["reservation"]).data,
                    status=status.HTTP_201_CREATED,
                )
            else:
                return Response(
                    {"error": result["message"]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        except Exception as e:
            logger.error(f"Error creating reservation: {e!s}")
            return Response(
                {"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


@extend_schema_view(
    patch=extend_schema(
        tags=["Inventory"],
        description="Update a stock reservation (fulfill or cancel)",
        request=StockReservationUpdateSerializer,
        responses={200: StockReservationSerializer()},
    )
)
class UpdateStockReservationView(generics.GenericAPIView):
    """Update a stock reservation (fulfill or cancel)"""

    serializer_class = StockReservationUpdateSerializer
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request, reservation_id):
        if is_swagger_request(self):
            return Response({"message": "Reservation updated (mock)"})

        reservation = get_object_or_404(StockReservation, id=reservation_id)

        user = request.user
        if not user.is_admin_user and reservation.inventory.product.farmer != user:
            return Response(
                {"error": "You do not have permission to update this reservation"},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            new_status = serializer.validated_data["status"]

            if new_status == "fulfilled":
                result = StockReservationService.confirm_reservation(
                    reservation.order_id
                )
            elif new_status == "cancelled":
                result = StockReservationService.cancel_reservation(
                    reservation.order_id
                )
            else:
                reservation.status = new_status
                reservation.save()
                result = {"success": True, "reservation": reservation}

            if result["success"]:
                updated_reservation = StockReservation.objects.get(id=reservation_id)
                return Response(
                    StockReservationSerializer(updated_reservation).data,
                    status=status.HTTP_200_OK,
                )
            else:
                return Response(
                    {"error": result.get("message", "Failed to update reservation")},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        except Exception as e:
            logger.error(f"Error updating reservation: {e!s}")
            return Response(
                {"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


@extend_schema_view(
    get=extend_schema(
        tags=["Inventory"],
        description="Get stock analytics",
        responses={200: OpenApiResponse(description="Analytics data")},
    )
)
class StockAnalyticsView(generics.GenericAPIView):
    """Get stock analytics and insights"""

    permission_classes = [permissions.IsAuthenticated]
    serializer_class = None  # No serializer needed for this endpoint

    def get(self, request):
        if is_swagger_request(self):
            return Response({"message": "Analytics mock data"})

        user = request.user
        analytics = InventoryAnalyticsService.get_inventory_analytics(user)

        return Response(analytics)


@extend_schema_view(
    post=extend_schema(
        tags=["Inventory"],
        description="Bulk update stock",
        request=BulkUpdateStockSerializer,
        responses={200: OpenApiResponse(description="Bulk update results")},
    )
)
class BulkUpdateStockView(generics.GenericAPIView):
    """Bulk update stock for multiple products"""

    serializer_class = BulkUpdateStockSerializer
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        if is_swagger_request(self):
            return Response({"message": "Bulk update completed (mock)"})

        if not request.user.is_admin_user:
            return Response(
                {"error": "Admin access required"},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        results = []
        errors = []

        with transaction.atomic():
            for update in serializer.validated_data["updates"]:
                try:
                    inventory = get_object_or_404(Inventory, id=update["inventory_id"])
                    result = InventoryService.update_stock(
                        inventory.product,
                        request.user,
                        update["quantity"],
                        update.get("reason", "Bulk update"),
                    )
                    if result["success"]:
                        results.append(
                            {
                                "inventory_id": str(inventory.id),
                                "status": "success",
                            }
                        )
                    else:
                        errors.append(
                            {
                                "inventory_id": str(inventory.id),
                                "error": result["message"],
                            }
                        )
                except Exception as e:
                    errors.append(
                        {
                            "inventory_id": update.get("inventory_id"),
                            "error": str(e),
                        }
                    )

        return Response(
            {
                "total": len(serializer.validated_data["updates"]),
                "successful": len(results),
                "failed": len(errors),
                "results": results,
                "errors": errors,
            }
        )
