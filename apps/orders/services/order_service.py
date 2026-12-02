import logging
from decimal import Decimal

from django.db import models, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.cart.models import Cart
from apps.notifications.choices import (
    NotificationCategory,
    NotificationPriority,
    NotificationType,
)
from apps.notifications.models import Notification
from apps.orders.models import Order, OrderActivity, OrderItem
from apps.orders.tasks import send_order_confirmation_email
from apps.products.models import InventoryHistory

logger = logging.getLogger(__name__)


class OrderService:
    """Business logic for order operations"""

    @staticmethod
    @transaction.atomic
    def create_order_from_cart(user, order_data, request_ip=None):
        """Create order from user's cart"""
        try:
            cart = get_object_or_404(Cart, user=user)

            if cart.total_items == 0:
                return {
                    "success": False,
                    "message": "Cart is empty",
                    "errors": {"cart": "No items to checkout"},
                }

            # Validate cart items stock
            for item in cart.items.all():
                if item.quantity > item.product.quantity:
                    return {
                        "success": False,
                        "message": f"Only {item.product.quantity} {item.product.unit} in stock",
                        "errors": {"stock": item.product.name},
                    }

            # Create order
            order = Order.objects.create(
                user=user,
                subtotal=cart.subtotal,
                delivery_fee=cart.delivery_fee,
                tax=cart.tax,
                total=cart.total,
                payment_method=order_data["payment_method"],
                shipping_address=order_data["shipping_address"],
                shipping_city=order_data["shipping_city"],
                shipping_zip_code=order_data["shipping_zip_code"],
                shipping_phone=order_data["shipping_phone"],
                customer_note=order_data.get("customer_note", ""),
            )

            # Create order items and update inventory
            for cart_item in cart.items.all():
                OrderItem.objects.create(
                    order=order,
                    product=cart_item.product,
                    product_name=cart_item.product.name,
                    product_price=cart_item.product.price,
                    quantity=cart_item.quantity,
                    unit_price=cart_item.unit_price,
                    total_price=cart_item.total_price,
                )

                # Update product inventory
                cart_item.product.quantity -= cart_item.quantity
                cart_item.product.save()

                InventoryHistory.objects.create(
                    product=cart_item.product,
                    user=user,
                    change_type=InventoryHistory.ChangeType.ORDER,
                    quantity_change=-cart_item.quantity,
                    previous_quantity=cart_item.product.quantity
                    + cart_item.quantity,
                    new_quantity=cart_item.product.quantity,
                    reason=f"Order #{order.order_number}",
                    reference_id=str(order.id),
                )

            # Log order activity
            OrderActivity.objects.create(
                order=order,
                activity_type=OrderActivity.ActivityType.CREATED,
                description="Order created via cart checkout",
                performed_by=user,
                ip_address=request_ip or "system",
            )

            # **NEW: Create in-app notification for the user**
            notification = Notification.objects.create(
                user=user,
                notification_type=NotificationType.IN_APP,
                category=NotificationCategory.ORDER,
                priority=NotificationPriority.HIGH,
                title=f"Order Confirmed - #{order.order_number}",
                message=f"Your order #{order.order_number} has been confirmed. Total: KES {order.total}",
                reference_id=str(order.id),
                metadata={
                    "order_id": str(order.id),
                    "order_number": order.order_number,
                    "total": str(order.total),
                },
            )
            logger.info(
                f"In-app notification created for order {order.order_number}: {notification.id}"
            )

            # Clear cart
            cart.clear()

            # Send confirmation email (async)
            send_order_confirmation_email.delay(order.id)

            logger.info(f"Order {order.order_number} created for user {user.email}")

            return {
                "success": True,
                "order": order,
                "message": f"Order {order.order_number} created successfully",
            }

        except Exception as e:
            logger.error(f"Error creating order: {str(e)}")
            return {
                "success": False,
                "message": "Failed to create order",
                "errors": {"system": str(e)},
            }

    @staticmethod
    def get_user_orders(user, filters=None):
        """Get orders for a user with optional filters"""
        queryset = Order.objects.filter(user=user)

        if filters:
            if filters.get("status"):
                queryset = queryset.filter(order_status=filters["status"])
            if filters.get("from_date"):
                queryset = queryset.filter(
                    created_at__date__gte=filters["from_date"]
                )
            if filters.get("to_date"):
                queryset = queryset.filter(
                    created_at__date__lte=filters["to_date"]
                )

        return queryset.select_related("user").order_by("-created_at")

    @staticmethod
    def get_farmer_orders(farmer):
        """Get orders containing farmer's products"""
        if not farmer.is_farmer:
            return Order.objects.none()

        return (
            Order.objects.filter(items__product__farmer=farmer)
            .distinct()
            .select_related("user")
        )

    @staticmethod
    @transaction.atomic
    def cancel_order(order, user, request_ip=None):
        """Cancel order and restore inventory"""
        if not order.can_cancel:
            return {
                "success": False,
                "message": f"Order cannot be cancelled in {order.order_status} status",
            }

        # Restore inventory for each item
        for item in order.items.all():
            if item.product:
                item.product.quantity += item.quantity
                item.product.save()

                InventoryHistory.objects.create(
                    product=item.product,
                    user=user,
                    change_type=InventoryHistory.ChangeType.RETURN,
                    quantity_change=item.quantity,
                    previous_quantity=item.product.quantity - item.quantity,
                    new_quantity=item.product.quantity,
                    reason=f"Order cancelled - {order.order_number}",
                    reference_id=str(order.id),
                )

        # Update order status
        order.order_status = Order.OrderStatus.CANCELLED
        order.cancelled_at = timezone.now()
        order.save()

        # **NEW: Create in-app notification for cancellation**
        Notification.objects.create(
            user=order.user,
            notification_type=NotificationType.IN_APP,
            category=NotificationCategory.ORDER,
            priority=NotificationPriority.HIGH,
            title=f"Order Cancelled - #{order.order_number}",
            message=f"Your order #{order.order_number} has been cancelled.",
            reference_id=str(order.id),
            metadata={
                "order_id": str(order.id),
                "order_number": order.order_number,
                "cancelled_by": user.email,
            },
        )

        # Log activity
        OrderActivity.objects.create(
            order=order,
            activity_type=OrderActivity.ActivityType.CANCELLED,
            description=f"Order cancelled by {user.email}",
            performed_by=user,
            ip_address=request_ip or "system",
        )

        logger.info(f"Order {order.order_number} cancelled by {user.email}")

        return {"success": True, "message": "Order cancelled successfully"}

    @staticmethod
    @transaction.atomic
    def update_order_status(order, new_status, user, request_ip=None):
        """Update order status and log activity"""
        old_status = order.order_status
        order.order_status = new_status
        order.save()

        # Set specific timestamps based on status
        if new_status == Order.OrderStatus.PAID:
            order.paid_at = timezone.now()
            order.save()
        elif new_status == Order.OrderStatus.DELIVERED:
            order.delivered_at = timezone.now()
            order.save()

        # Create notification for status change
        Notification.objects.create(
            user=order.user,
            notification_type=NotificationType.IN_APP,
            category=NotificationCategory.ORDER,
            priority=NotificationPriority.NORMAL,
            title=f"Order {new_status} - #{order.order_number}",
            message=f"Your order #{order.order_number} has been {new_status}.",
            reference_id=str(order.id),
            metadata={
                "order_id": str(order.id),
                "order_number": order.order_number,
                "old_status": old_status,
                "new_status": new_status,
            },
        )

        # Log activity
        OrderActivity.objects.create(
            order=order,
            activity_type=OrderActivity.ActivityType.STATUS_CHANGED,
            description=f"Order status changed from {old_status} to {new_status} by {user.email}",
            performed_by=user,
            ip_address=request_ip or "system",
            old_status=old_status,
            new_status=new_status,
        )

        logger.info(f"Order {order.order_number} status changed to {new_status} by {user.email}")

        return {"success": True, "message": f"Order status updated to {new_status}"}

    @staticmethod
    @transaction.atomic
    def process_payment(order, user, payment_data, request_ip=None):
        """Process order payment"""
        # Update order payment status
        order.payment_status = Order.PaymentStatus.PAID
        order.payment_method = payment_data.get("payment_method", order.payment_method)
        order.paid_at = timezone.now()
        order.save()

        # Create notification for payment
        Notification.objects.create(
            user=order.user,
            notification_type=NotificationType.IN_APP,
            category=NotificationCategory.PAYMENT,
            priority=NotificationPriority.HIGH,
            title=f"Payment Received - #{order.order_number}",
            message=f"Payment of KES {order.total} received for order #{order.order_number}.",
            reference_id=str(order.id),
            metadata={
                "order_id": str(order.id),
                "order_number": order.order_number,
                "amount": str(order.total),
                "payment_method": order.payment_method,
            },
        )

        # Log activity
        OrderActivity.objects.create(
            order=order,
            activity_type=OrderActivity.ActivityType.PAID,
            description=f"Payment processed for order {order.order_number}",
            performed_by=user,
            ip_address=request_ip or "system",
        )

        logger.info(f"Payment processed for order {order.order_number} by {user.email}")

        return {"success": True, "message": "Payment processed successfully"}

    @staticmethod
    def get_order_summary(order):
        """Get order summary with calculated fields"""
        return {
            "order": order,
            "subtotal": order.subtotal,
            "delivery_fee": order.delivery_fee,
            "tax": order.tax,
            "discount": order.discount,
            "total": order.total,
            "items_count": order.items.count(),
            "total_items": sum(item.quantity for item in order.items.all()),
        }

    @staticmethod
    def can_user_modify_order(order, user):
        """Check if user can modify the order"""
        return order.user == user or user.is_admin_user

    @staticmethod
    def get_order_by_number(order_number, user=None):
        """Get order by order number with permission check"""
        queryset = Order.objects.select_related("user", "items__product")

        if user and not user.is_admin_user:
            queryset = queryset.filter(user=user)

        return get_object_or_404(queryset, order_number=order_number)