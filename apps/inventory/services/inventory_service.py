import logging
from decimal import Decimal

from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone

from apps.accounts.models import User
from apps.inventory.models import (
    Inventory,
    InventoryMovement,
    StockAlert,
    StockReservation,
)
from apps.products.models import Product

logger = logging.getLogger(__name__)


class InventoryService:
    """Core inventory business logic"""

    @staticmethod
    def get_inventory_for_user(user, filters=None):
        """
        Get inventory based on user role and filters
        Returns queryset
        """
        if user.is_admin_user:
            queryset = Inventory.objects.all()
        else:
            queryset = Inventory.objects.filter(product__farmer=user)

        if filters:
            status_filter = filters.get("status")
            if status_filter:
                queryset = queryset.filter(status=status_filter)

            low_stock = filters.get("low_stock")
            if low_stock == "true":
                queryset = queryset.filter(quantity__lte=F("minimum_stock"))

        return queryset.select_related("product", "product__farmer")

    @staticmethod
    def get_or_create_inventory(product):
        """Get or create inventory for a product"""
        inventory, created = Inventory.objects.get_or_create(product=product)
        return inventory

    @staticmethod
    @transaction.atomic
    def update_stock(
        product, user, new_quantity, reason="Manual stock update"
    ):
        """
        Update product stock to a specific quantity
        Returns: {'success': bool, 'inventory': Inventory, 'message': str}
        """
        # Check permission
        if not user.is_admin_user and product.farmer != user:
            return {
                "success": False,
                "message": "You do not have permission to update this product",
            }

        # Get or create inventory
        inventory = InventoryService.get_or_create_inventory(product)
        old_quantity = inventory.quantity

        # Update stock
        inventory.quantity = new_quantity
        if new_quantity > old_quantity:
            inventory.last_restocked = timezone.now()
        inventory.save()
        inventory.update_stock_status()

        # Create stock movement record
        InventoryMovement.objects.create(
            inventory=inventory,
            user=user,
            movement_type=InventoryMovement.MovementType.ADJUSTMENT,
            quantity=Decimal(new_quantity - old_quantity),
            previous_quantity=Decimal(old_quantity),
            new_quantity=Decimal(new_quantity),
            reason=reason,
        )

        # Check and create alert if low stock
        if inventory.is_low_stock():
            InventoryService.create_low_stock_alert(inventory, product)

        logger.info(
            f"Stock updated for {product.name} by {user.email}: {old_quantity} -> {new_quantity}"
        )

        return {
            "success": True,
            "inventory": inventory,
            "message": f"Stock updated from {old_quantity} to {new_quantity}",
        }

    @staticmethod
    @transaction.atomic
    def adjust_stock(product, user, quantity, adjustment_type, reason):
        """
        Add or subtract stock from inventory
        Returns: {'success': bool, 'inventory': Inventory, 'message': str}
        """
        # Check permission
        if not user.is_admin_user and product.farmer != user:
            return {
                "success": False,
                "message": "You do not have permission to update this product",
            }

        inventory = InventoryService.get_or_create_inventory(product)
        old_quantity = inventory.quantity

        if adjustment_type == "add":
            inventory.quantity += quantity
            movement_quantity = quantity
            movement_type = InventoryMovement.MovementType.ADD
            message = f"Added {quantity} units"
        else:
            if quantity > inventory.quantity:
                return {
                    "success": False,
                    "message": f"Cannot subtract {quantity}. Only {inventory.quantity} available",
                }
            inventory.quantity -= quantity
            movement_quantity = -quantity
            movement_type = InventoryMovement.MovementType.REMOVE
            message = f"Subtracted {quantity} units"

        if adjustment_type == "add":
            inventory.last_restocked = timezone.now()

        inventory.save()
        inventory.update_stock_status()

        InventoryMovement.objects.create(
            inventory=inventory,
            user=user,
            movement_type=movement_type,
            quantity=Decimal(movement_quantity),
            previous_quantity=Decimal(old_quantity),
            new_quantity=Decimal(inventory.quantity),
            reason=reason,
        )

        # Check and create alert if low stock
        if inventory.is_low_stock():
            InventoryService.create_low_stock_alert(inventory, product)

        logger.info(
            f"Stock adjusted for {product.name} by {user.email}: {old_quantity} -> {inventory.quantity}"
        )

        return {"success": True, "inventory": inventory, "message": message}

    @staticmethod
    @transaction.atomic
    def bulk_update_stock(user, updates):
        """
        Bulk update stock for multiple products
        Returns: {'success': bool, 'results': list, 'summary': dict}
        """
        results = []
        successful = 0
        failed = 0

        for update in updates:
            product_id = update.get("product_id")
            quantity = update.get("quantity")
            reason = update.get("reason", "Bulk stock update")

            try:
                product = Product.objects.get(id=product_id)
                result = InventoryService.update_stock(
                    product, user, quantity, reason
                )

                if result["success"]:
                    successful += 1
                    results.append(
                        {
                            "product_id": str(product_id),
                            "success": True,
                            "new_quantity": float(quantity),
                        }
                    )
                else:
                    failed += 1
                    results.append(
                        {
                            "product_id": str(product_id),
                            "success": False,
                            "error": result["message"],
                        }
                    )

            except Product.DoesNotExist:
                failed += 1
                results.append(
                    {
                        "product_id": str(product_id),
                        "success": False,
                        "error": "Product not found",
                    }
                )

        return {
            "success": True,
            "results": results,
            "summary": {
                "total": len(updates),
                "successful": successful,
                "failed": failed,
            },
        }

    @staticmethod
    def create_low_stock_alert(inventory, product):
        """Create low stock alert if not exists"""
        alert, created = StockAlert.objects.get_or_create(
            inventory=inventory,
            alert_type=StockAlert.AlertType.LOW_STOCK,
            defaults={
                "message": f"Low stock alert: {product.name} has {inventory.quantity} {product.unit} remaining",
                "is_resolved": False,
            },
        )

        if created:
            logger.info(f"Low stock alert created for product: {product.name}")
            # Trigger async notification
            try:
                from apps.notifications.tasks import send_low_stock_alert
                send_low_stock_alert.delay(product.id, product.farmer.id)
            except ImportError:
                logger.warning("Notification task not available")

        return alert

    @staticmethod
    def resolve_stock_alert(alert, user):
        """Resolve a stock alert"""
        if not user.is_admin_user and alert.inventory.product.farmer != user:
            return {
                "success": False,
                "message": "You do not have permission to resolve this alert",
            }

        alert.resolve()

        logger.info(
            f"Stock alert resolved for {alert.inventory.product.name} by {user.email}"
        )

        return {"success": True, "message": "Alert resolved successfully"}

    @staticmethod
    def get_low_stock_report(user):
        """Get low stock report for user"""
        if user.is_admin_user:
            return Inventory.objects.filter(quantity__lte=F("minimum_stock"))
        return Inventory.objects.filter(
            product__farmer=user, quantity__lte=F("minimum_stock")
        )

    @staticmethod
    def get_stock_summary(user):
        """Get stock summary statistics"""
        if user.is_admin_user:
            inventory = Inventory.objects.all()
        else:
            inventory = Inventory.objects.filter(product__farmer=user)

        total_products = inventory.count()
        total_quantity = (
            inventory.aggregate(total=Sum("quantity"))["total"] or 0
        )
        low_stock_count = inventory.filter(
            quantity__lte=F("minimum_stock")
        ).count()
        out_of_stock_count = inventory.filter(quantity=0).count()

        # Stock value calculation
        stock_value = 0
        for inv in inventory.select_related("product"):
            stock_value += float(inv.quantity) * float(inv.product.price)

        return {
            "total_products": total_products,
            "total_quantity": float(total_quantity),
            "low_stock_count": low_stock_count,
            "out_of_stock_count": out_of_stock_count,
            "stock_value": round(stock_value, 2),
            "healthy_stock_count": total_products
            - low_stock_count
            - out_of_stock_count,
        }


class InventoryMovementService:
    """Service for stock movement tracking"""

    @staticmethod
    def get_movement_history(user, movement_type=None, limit=200):
        """Get stock movement history for user"""
        if user.is_admin_user:
            queryset = InventoryMovement.objects.all()
        else:
            queryset = InventoryMovement.objects.filter(
                inventory__product__farmer=user
            )

        if movement_type:
            queryset = queryset.filter(movement_type=movement_type)

        return queryset.select_related("inventory__product", "user")[:limit]

    @staticmethod
    def create_movement(
        inventory,
        user,
        movement_type,
        quantity,
        previous_quantity,
        new_quantity,
        reason=None,
        reference_id=None,
    ):
        """Create a stock movement record"""
        return InventoryMovement.objects.create(
            inventory=inventory,
            user=user,
            movement_type=movement_type,
            quantity=Decimal(quantity),
            previous_quantity=Decimal(previous_quantity),
            new_quantity=Decimal(new_quantity),
            reason=reason or "",
            reference_id=reference_id or "",
        )


class StockAlertService:
    """Service for stock alert management"""

    @staticmethod
    def get_alerts(user, status_filter=None):
        """Get stock alerts for user"""
        if user.is_admin_user:
            queryset = StockAlert.objects.all()
        else:
            queryset = StockAlert.objects.filter(
                inventory__product__farmer=user
            )

        if status_filter:
            queryset = queryset.filter(is_resolved=(status_filter == "resolved"))

        return queryset.select_related("inventory__product")

    @staticmethod
    def create_alert(inventory, alert_type, message):
        """Create a new stock alert"""
        return StockAlert.objects.create(
            inventory=inventory,
            alert_type=alert_type,
            message=message,
            is_resolved=False,
        )

    @staticmethod
    def get_pending_alerts(user):
        """Get pending alerts for user"""
        if user.is_admin_user:
            return StockAlert.objects.filter(is_resolved=False)
        return StockAlert.objects.filter(
            inventory__product__farmer=user,
            is_resolved=False,
        )


class StockReservationService:
    """Service for stock reservations (for orders)"""

    @staticmethod
    def create_reservation(inventory, user, order_id, quantity, expires_minutes=30):
        """
        Create a temporary inventory reservation for an order
        Returns: {'success': bool, 'reservation': StockReservation, 'message': str}
        """
        if quantity > inventory.available_quantity:
            return {
                "success": False,
                "message": f"Insufficient stock. Available: {inventory.available_quantity}",
            }

        expires_at = timezone.now() + timezone.timedelta(
            minutes=expires_minutes
        )

        reservation = StockReservation.objects.create(
            inventory=inventory,
            user=user,
            order_id=order_id,
            quantity=Decimal(quantity),
            expires_at=expires_at,
            status=StockReservation.Status.ACTIVE,
        )

        # Reserve the stock
        inventory.reserved_quantity += quantity
        inventory.save()

        logger.info(
            f"Reservation created for order {order_id}: {quantity} units"
        )

        return {
            "success": True,
            "reservation": reservation,
            "message": f"Reservation created. Expires at {expires_at}",
        }

    @staticmethod
    def confirm_reservation(order_id):
        """
        Confirm a reservation (convert to actual sale)
        Returns: {'success': bool, 'message': str}
        """
        reservations = StockReservation.objects.filter(
            order_id=order_id,
            status=StockReservation.Status.ACTIVE,
        )

        confirmed_count = 0
        for reservation in reservations:
            reservation.status = StockReservation.Status.FULFILLED
            reservation.save()

            # Deduct stock permanently
            inventory = reservation.inventory
            inventory.quantity -= reservation.quantity
            inventory.reserved_quantity -= reservation.quantity
            inventory.save()
            inventory.update_stock_status()
            confirmed_count += 1

        logger.info(
            f"Confirmed {confirmed_count} reservations for order {order_id}"
        )

        return {
            "success": True,
            "confirmed_count": confirmed_count,
            "message": f"Confirmed {confirmed_count} reservations",
        }

    @staticmethod
    def cancel_reservation(order_id):
        """
        Cancel a reservation (release reserved stock)
        Returns: {'success': bool, 'message': str}
        """
        reservations = StockReservation.objects.filter(
            order_id=order_id,
            status=StockReservation.Status.ACTIVE,
        )

        cancelled_count = 0
        for reservation in reservations:
            reservation.status = StockReservation.Status.CANCELLED
            reservation.save()

            # Release reserved stock
            inventory = reservation.inventory
            inventory.reserved_quantity -= reservation.quantity
            inventory.save()
            cancelled_count += 1

        logger.info(
            f"Cancelled {cancelled_count} reservations for order {order_id}"
        )

        return {
            "success": True,
            "cancelled_count": cancelled_count,
            "message": f"Cancelled {cancelled_count} reservations",
        }

    @staticmethod
    def expire_old_reservations():
        """Expire reservations older than expiry time"""
        expired = StockReservation.objects.filter(
            status=StockReservation.Status.ACTIVE,
            expires_at__lt=timezone.now(),
        )

        expired_count = 0
        for reservation in expired:
            reservation.status = StockReservation.Status.EXPIRED
            reservation.save()

            # Release reserved stock
            inventory = reservation.inventory
            inventory.reserved_quantity -= reservation.quantity
            inventory.save()
            expired_count += 1

        logger.info(f"Expired {expired_count} inventory reservations")

        return {"success": True, "expired_count": expired_count}

    @staticmethod
    def get_active_reservations_for_order(order_id):
        """Get active reservations for a specific order"""
        return StockReservation.objects.filter(
            order_id=order_id,
            status=StockReservation.Status.ACTIVE,
        )


class InventoryAnalyticsService:
    """Service for inventory analytics"""

    @staticmethod
    def get_inventory_analytics(user):
        """Get comprehensive inventory analytics"""
        if user.is_admin_user:
            inventory = Inventory.objects.all()
        else:
            inventory = Inventory.objects.filter(product__farmer=user)

        total_products = inventory.count()
        total_value = sum(
            float(inv.quantity) * float(inv.product.price)
            for inv in inventory.select_related("product")
        )

        low_stock = inventory.filter(quantity__lte=F("minimum_stock")).count()
        out_of_stock = inventory.filter(quantity=0).count()
        in_stock = total_products - low_stock - out_of_stock

        # Top products by stock value
        top_products = []
        for inv in inventory.select_related("product").order_by("-quantity")[:10]:
            top_products.append({
                "product_id": str(inv.product.id),
                "product_name": inv.product.name,
                "quantity": float(inv.quantity),
                "value": float(inv.quantity) * float(inv.product.price),
            })

        return {
            "total_products": total_products,
            "total_value": round(total_value, 2),
            "stock_status": {
                "in_stock": in_stock,
                "low_stock": low_stock,
                "out_of_stock": out_of_stock,
            },
            "top_products": top_products,
            "low_stock_alerts": StockAlert.objects.filter(
                inventory__in=inventory,
                is_resolved=False
            ).count(),
        }
