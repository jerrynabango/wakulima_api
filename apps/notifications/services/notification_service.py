import logging

from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.html import strip_tags

from apps.notifications.choices import (
    NotificationCategory,
    NotificationPriority,
    NotificationType,
)
from apps.notifications.models import Notification

logger = logging.getLogger(__name__)


class NotificationService:
    """Main notification service that orchestrates email and SMS"""

    def __init__(self):
        self.from_email = settings.DEFAULT_FROM_EMAIL
        self.email_service = None
        self.sms_service = None

        # Initialize services if available
        try:
            from apps.notifications.services.email_service import EmailService
            self.email_service = EmailService()
        except ImportError:
            logger.warning("EmailService not available")

        try:
            from apps.notifications.services.sms_service import AfricaTalkingSMSService
            self.sms_service = AfricaTalkingSMSService()
        except ImportError:
            logger.warning("SMSService not available")

    def send_notification(
        self,
        user,
        title,
        message,
        category,
        priority=NotificationPriority.NORMAL,
        send_email=True,
        send_sms=False,
        email_template_type=None,
        sms_template_type=None,
        reference_id=None,
        metadata=None,
    ):
        """
        Send notification to user via specified channels

        Returns: dict with results for each channel
        """
        results = {"email": None, "sms": None, "notification": None}

        # Create in-app notification
        notification = Notification.objects.create(
            user=user,
            notification_type=NotificationType.IN_APP,
            category=category,
            priority=priority,
            title=title,
            message=message,
            reference_id=reference_id,
            metadata=metadata or {},
        )
        results["notification"] = {"id": str(notification.id)}

        # Send email if requested
        if send_email and user.email:
            email_result = self._send_email_notification(
                user,
                title,
                message,
                email_template_type,
                reference_id,
                metadata,
                order_id=reference_id,
            )
            results["email"] = email_result
            if email_result.get("success"):
                logger.info(f"Email sent to {user.email} for {title}")
            else:
                logger.error(f"Failed to send email to {user.email}: {email_result.get('error')}")

        # Send SMS if requested
        if send_sms and user.phone_number:
            sms_result = self._send_sms_notification(
                user, message, sms_template_type, reference_id, metadata
            )
            results["sms"] = sms_result

        return results

    def _send_email_notification(
        self,
        user,
        subject,
        message,
        template_type,
        reference_id,
        metadata,
        order_id=None,
    ):
        """Send email notification directly via SMTP"""
        try:
            # Prepare context for template
            context = {
                "user": user,
                "title": subject,
                "message": message,
                "support_email": settings.SUPPORT_EMAIL
                or settings.DEFAULT_FROM_EMAIL,
                "frontend_url": settings.FRONTEND_URL,
                "year": timezone.now().year,
            }

            # If it's an order notification, add order details
            if order_id and template_type == "order_confirmation":
                from apps.orders.models import Order

                try:
                    order = Order.objects.get(id=order_id)
                    context["order"] = order
                    context["items"] = order.items.all()
                    context["order_url"] = f"{settings.FRONTEND_URL}/orders/{order.id}"
                except Order.DoesNotExist:
                    logger.warning(f"Order {order_id} not found for email notification")

            # Send email using EmailService if available
            if self.email_service:
                result = self.email_service.send_email(
                    to_email=user.email,
                    subject=subject,
                    template_type=template_type or "default",
                    context=context,
                )
                return result
            else:
                # Fallback to plain email if EmailService not available
                plain_message = f"{subject}\n\n{message}"
                send_mail(
                    subject=subject,
                    message=plain_message,
                    from_email=self.from_email,
                    recipient_list=[user.email],
                    fail_silently=False,
                )
                return {"success": True, "message": "Email sent via fallback"}

        except Exception as e:
            logger.error(f"Failed to send email to {user.email}: {str(e)}")
            return {"success": False, "error": str(e)}

    def _send_sms_notification(
        self, user, message, template_type, reference_id, metadata
    ):
        """Send SMS notification"""
        try:
            if self.sms_service:
                result = self.sms_service.send_sms(
                    to_phone=user.phone_number,
                    message=message,
                    template_type=template_type or "default",
                    reference_id=reference_id,
                    metadata=metadata,
                )
                return result
            else:
                return {"success": False, "error": "SMS service not configured"}
        except Exception as e:
            logger.error(f"Failed to send SMS to {user.phone_number}: {str(e)}")
            return {"success": False, "error": str(e)}

    def send_order_confirmation(self, order):
        """Send order confirmation notification"""
        user = order.user

        title = f"Order Confirmed - #{order.order_number}"
        message = f"Your order #{order.order_number} has been confirmed. Total: KES {order.total}"

        return self.send_notification(
            user=user,
            title=title,
            message=message,
            category=NotificationCategory.ORDER,
            priority=NotificationPriority.HIGH,
            send_email=True,
            email_template_type="order_confirmation",
            reference_id=str(order.id),
            metadata={
                "order_id": str(order.id),
                "order_number": order.order_number,
                "total": str(order.total),
            },
        )

    def send_payment_received(self, payment):
        """Send payment received notification"""
        user = payment.user
        order = payment.order

        title = f"Payment Received - Order #{order.order_number}"
        message = f"We've received your payment of KES {payment.amount} for order #{order.order_number}"

        return self.send_notification(
            user=user,
            title=title,
            message=message,
            category=NotificationCategory.PAYMENT,
            priority=NotificationPriority.HIGH,
            send_email=True,
            email_template_type="payment_received",
            reference_id=str(payment.id),
            metadata={
                "payment_id": str(payment.id),
                "order_id": str(order.id),
                "amount": str(payment.amount),
            },
        )

    def send_payment_failed(self, payment):
        """Send payment failed notification"""
        user = payment.user
        order = payment.order

        title = f"Payment Failed - Order #{order.order_number}"
        message = f"Your payment of KES {payment.amount} for order #{order.order_number} failed. Please try again."

        return self.send_notification(
            user=user,
            title=title,
            message=message,
            category=NotificationCategory.PAYMENT,
            priority=NotificationPriority.HIGH,
            send_email=True,
            email_template_type="payment_failed",
            reference_id=str(payment.id),
            metadata={
                "payment_id": str(payment.id),
                "order_id": str(order.id),
                "amount": str(payment.amount),
            },
        )

    def send_order_shipped(self, order):
        """Send order shipped notification"""
        user = order.user

        title = f"Order Shipped - #{order.order_number}"
        message = f"Your order #{order.order_number} has been shipped!"

        return self.send_notification(
            user=user,
            title=title,
            message=message,
            category=NotificationCategory.ORDER,
            priority=NotificationPriority.HIGH,
            send_email=True,
            email_template_type="order_shipped",
            reference_id=str(order.id),
            metadata={
                "order_id": str(order.id),
                "order_number": order.order_number,
                "tracking_number": order.tracking_number,
            },
        )

    def send_order_delivered(self, order):
        """Send order delivered notification"""
        user = order.user

        title = f"Order Delivered - #{order.order_number}"
        message = f"Your order #{order.order_number} has been delivered!"

        return self.send_notification(
            user=user,
            title=title,
            message=message,
            category=NotificationCategory.ORDER,
            priority=NotificationPriority.HIGH,
            send_email=True,
            email_template_type="order_delivered",
            reference_id=str(order.id),
            metadata={
                "order_id": str(order.id),
                "order_number": order.order_number,
            },
        )

    def send_order_cancelled(self, order):
        """Send order cancelled notification"""
        user = order.user

        title = f"Order Cancelled - #{order.order_number}"
        message = f"Your order #{order.order_number} has been cancelled."

        return self.send_notification(
            user=user,
            title=title,
            message=message,
            category=NotificationCategory.ORDER,
            priority=NotificationPriority.HIGH,
            send_email=True,
            email_template_type="order_cancelled",
            reference_id=str(order.id),
            metadata={
                "order_id": str(order.id),
                "order_number": order.order_number,
            },
        )

    def send_low_stock_alert(self, product, farmer):
        """Send low stock alert to farmer"""
        title = f"Low Stock Alert: {product.name}"
        message = f"Your product {product.name} is running low! Current stock: {product.quantity} {product.unit}"

        return self.send_notification(
            user=farmer,
            title=title,
            message=message,
            category=NotificationCategory.ALERT,
            priority=NotificationPriority.URGENT,
            send_email=True,
            email_template_type="low_stock",
            reference_id=str(product.id),
            metadata={
                "product_id": str(product.id),
                "product_name": product.name,
                "quantity": str(product.quantity),
            },
        )

    def send_farmer_welcome(self, farmer):
        """Send welcome notification to farmer"""
        title = "Welcome to Wakulima as a Farmer!"
        message = "Your account has been upgraded to a farmer account. Start listing your products now!"

        return self.send_notification(
            user=farmer,
            title=title,
            message=message,
            category=NotificationCategory.FARMER,
            priority=NotificationPriority.HIGH,
            send_email=True,
            email_template_type="farmer_welcome",
            reference_id=str(farmer.id),
            metadata={
                "user_id": str(farmer.id),
                "role": "farmer",
            },
        )

    def send_password_reset(self, user, reset_token):
        """Send password reset notification"""
        title = "Password Reset Request"
        message = "You requested to reset your password. Click the link in your email to proceed."

        return self.send_notification(
            user=user,
            title=title,
            message=message,
            category=NotificationCategory.ACCOUNT,
            priority=NotificationPriority.HIGH,
            send_email=True,
            email_template_type="password_reset",
            metadata={
                "reset_token": reset_token,
            },
        )

    def send_email_verification(self, user, verification_token):
        """Send email verification notification"""
        title = "Verify Your Email"
        message = "Please verify your email address to complete your registration."

        return self.send_notification(
            user=user,
            title=title,
            message=message,
            category=NotificationCategory.ACCOUNT,
            priority=NotificationPriority.HIGH,
            send_email=True,
            email_template_type="email_verification",
            metadata={
                "verification_token": verification_token,
            },
        )


class InAppNotificationService:
    """Service for in-app notifications (read/unread tracking)"""

    @staticmethod
    def get_user_notifications(user, limit=50, unread_only=False):
        """Get notifications for a user"""
        queryset = Notification.objects.filter(user=user)

        if unread_only:
            queryset = queryset.filter(read=False)

        return queryset[:limit]

    @staticmethod
    def mark_as_read(notification_id, user):
        """Mark a notification as read"""
        try:
            notification = Notification.objects.get(
                id=notification_id, user=user
            )
            notification.read = True
            notification.read_at = timezone.now()
            notification.save()
            return {"success": True}
        except Notification.DoesNotExist:
            return {"success": False, "error": "Notification not found"}

    @staticmethod
    def mark_all_as_read(user):
        """Mark all notifications as read for a user"""
        count = Notification.objects.filter(user=user, read=False).update(
            read=True, read_at=timezone.now()
        )
        return {"success": True, "count": count}

    @staticmethod
    def get_unread_count(user):
        """Get unread notification count for a user"""
        return Notification.objects.filter(user=user, read=False).count()

    @staticmethod
    def delete_notification(notification_id, user):
        """Delete a notification"""
        try:
            notification = Notification.objects.get(id=notification_id, user=user)
            notification.delete()
            return {"success": True}
        except Notification.DoesNotExist:
            return {"success": False, "error": "Notification not found"}

    @staticmethod
    def delete_all_read_notifications(user):
        """Delete all read notifications for a user"""
        count = Notification.objects.filter(user=user, read=True).delete()
        return {"success": True, "count": count[0] if count else 0}
