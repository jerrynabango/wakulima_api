import logging

from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from apps.orders.models import Order
from apps.notifications.services import NotificationService

logger = logging.getLogger(__name__)


@receiver(post_save, sender=Order)
def send_order_notification(sender, instance, created, **kwargs):
    """Send notification when order is created"""
    if created:
        try:
            notification_service = NotificationService()
            
            # Send order confirmation notification
            notification_service.send_order_confirmation(instance)
            
            # Create in-app notification
            from apps.notifications.models import Notification
            from apps.notifications.choices import NotificationCategory, NotificationPriority, NotificationType
            
            Notification.objects.create(
                user=instance.user,
                notification_type=NotificationType.IN_APP,
                category=NotificationCategory.ORDER,
                priority=NotificationPriority.HIGH,
                title=f"Order Confirmed - #{instance.order_number}",
                message=f"Your order #{instance.order_number} has been confirmed. Total: KES {instance.total}",
                reference_id=str(instance.id),
                metadata={
                    "order_id": str(instance.id),
                    "order_number": instance.order_number,
                    "total": str(instance.total),
                }
            )
            
            logger.info(f"Order notification sent for order {instance.order_number}")
            
        except Exception as e:
            logger.error(f"Failed to send order notification: {str(e)}")


@receiver(post_save, sender=Order)
def send_order_status_notification(sender, instance, created, **kwargs):
    """Send notification when order status changes"""
    if not created:
        try:
            old_instance = sender.objects.get(pk=instance.pk)
            if old_instance.order_status != instance.order_status:
                # Send status update notification
                notification_service = NotificationService()
                # This would send an email or in-app notification
                logger.info(f"Order {instance.order_number} status changed from {old_instance.order_status} to {instance.order_status}")
                
        except sender.DoesNotExist:
            pass
        except Exception as e:
            logger.error(f"Failed to send order status notification: {str(e)}")
