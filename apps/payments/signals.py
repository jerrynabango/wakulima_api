import logging

from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from apps.payments.models import Payment
from apps.orders.models import Order

logger = logging.getLogger(__name__)


@receiver(post_save, sender=Payment)
def payment_status_change_handler(sender, instance, created, **kwargs):
    """
    Handle payment status changes
    """
    if not created and instance.pk:
        try:
            old_instance = sender.objects.get(pk=instance.pk)
            if old_instance.status != instance.status:
                # Log status change
                logger.info(f"Payment {instance.id} status changed from {old_instance.status} to {instance.status}")

                # If payment is successful, update order payment status
                if instance.status == Payment.PaymentStatus.SUCCESS:
                    order = instance.order
                    order.payment_status = Order.PaymentStatus.PAID
                    order.paid_at = instance.paid_at or instance.updated_at
                    order.save()
                    logger.info(f"Order {order.order_number} marked as paid")

                    # Create activity log for order
                    from apps.orders.models import OrderActivity
                    OrderActivity.objects.create(
                        order=order,
                        activity_type=OrderActivity.ActivityType.PAYMENT_CONFIRMED,
                        description=f"Payment successful - Amount: {instance.amount} {instance.currency}",
                        performed_by=instance.user,
                    )

                # If payment failed, update order payment status
                elif instance.status == Payment.PaymentStatus.FAILED:
                    order = instance.order
                    order.payment_status = Order.PaymentStatus.FAILED
                    order.save()
                    logger.info(f"Order {order.order_number} payment failed")

        except sender.DoesNotExist:
            pass
        except Exception as e:
            logger.error(f"Error in payment status change handler: {str(e)}")
