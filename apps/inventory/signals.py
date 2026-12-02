import logging

from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from apps.inventory.models import Inventory
from apps.products.models import Product

logger = logging.getLogger(__name__)


@receiver(pre_save, sender=Inventory)
def check_low_stock_alert(sender, instance, **kwargs):
    """Check if stock is low and trigger alert"""
    if instance.pk:
        try:
            old_instance = sender.objects.get(pk=instance.pk)
            
            # Check if stock just fell below minimum
            if old_instance.quantity > instance.minimum_stock and instance.quantity <= instance.minimum_stock:
                logger.warning(f"Low stock alert for product {instance.product.name}: {instance.quantity} {instance.product.unit_type}")
                
                # Create low stock alert
                from apps.inventory.models import StockAlert
                StockAlert.objects.create(
                    inventory=instance,
                    alert_type=StockAlert.AlertType.LOW_STOCK,
                    message=f"Low stock alert: {instance.product.name} has {instance.quantity} {instance.product.unit_type} remaining",
                    status=StockAlert.AlertStatus.PENDING,
                )
                
        except sender.DoesNotExist:
            pass
        except Exception as e:
            logger.error(f"Error checking low stock: {str(e)}")


@receiver(post_save, sender=Inventory)
def update_product_quantity(sender, instance, created, **kwargs):
    """Update product quantity when inventory changes"""
    try:
        # Update product quantity
        product = instance.product
        product.quantity = instance.quantity
        product.save(update_fields=["quantity"])
        
        # Update product status based on stock
        if instance.quantity <= 0:
            product.is_available = False
            product.status = Product.ProductStatus.OUT_OF_STOCK
        elif instance.quantity <= instance.minimum_stock:
            product.is_available = True
            product.status = Product.ProductStatus.ACTIVE
        else:
            product.is_available = True
            if product.status == Product.ProductStatus.OUT_OF_STOCK:
                product.status = Product.ProductStatus.ACTIVE
        product.save(update_fields=["is_available", "status"])
        
        logger.info(f"Product {product.name} quantity updated to {instance.quantity}")
        
    except Exception as e:
        logger.error(f"Error updating product quantity: {str(e)}")
