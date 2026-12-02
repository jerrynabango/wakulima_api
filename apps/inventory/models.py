import uuid
from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import User
from apps.products.models import Product


class Inventory(models.Model):
    """Main inventory model linked to products"""

    class StockStatus(models.TextChoices):
        IN_STOCK = "in_stock", _("In Stock")
        LOW_STOCK = "low_stock", _("Low Stock")
        OUT_OF_STOCK = "out_of_stock", _("Out of Stock")
        DISCONTINUED = "discontinued", _("Discontinued")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    product = models.OneToOneField(
        Product,
        on_delete=models.CASCADE,
        related_name="inventory",
        verbose_name=_("product"),
    )

    # Stock levels
    quantity = models.DecimalField(
        _("current quantity"),
        max_digits=10,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )
    reserved_quantity = models.DecimalField(
        _("reserved quantity"),
        max_digits=10,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )

    # Thresholds
    minimum_stock = models.DecimalField(
        _("minimum stock"),
        max_digits=10,
        decimal_places=2,
        default=5,
        help_text=_("Alert when stock falls below this level"),
    )
    maximum_stock = models.DecimalField(
        _("maximum stock"),
        max_digits=10,
        decimal_places=2,
        blank=True,
        null=True,
        help_text=_("Maximum stock limit (optional)"),
    )
    reorder_point = models.DecimalField(
        _("reorder point"),
        max_digits=10,
        decimal_places=2,
        default=10,
        help_text=_("Stock level that triggers reorder"),
    )
    reorder_quantity = models.DecimalField(
        _("reorder quantity"),
        max_digits=10,
        decimal_places=2,
        default=20,
        help_text=_("Quantity to reorder when stock reaches reorder point"),
    )

    # Status
    status = models.CharField(
        _("stock status"),
        max_length=20,
        choices=StockStatus.choices,
        default=StockStatus.OUT_OF_STOCK,
    )

    # Location
    warehouse_location = models.CharField(
        _("warehouse location"), max_length=200, blank=True
    )
    shelf_number = models.CharField(
        _("shelf number"), max_length=50, blank=True
    )

    # Timestamps
    last_updated = models.DateTimeField(_("last updated"), auto_now=True)
    last_restocked = models.DateTimeField(
        _("last restocked"), blank=True, null=True
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    class Meta:
        verbose_name = _("inventory")
        verbose_name_plural = _("inventories")
        ordering = ["-last_updated"]
        indexes = [
            models.Index(fields=["product", "status"]),
            models.Index(fields=["quantity", "minimum_stock"]),
        ]

    def __str__(self):
        return f"{self.product.name} - {self.quantity} {self.product.unit}"

    @property
    def available_quantity(self):
        """Get available quantity (total - reserved)"""
        return self.quantity - self.reserved_quantity

    @property
    def stock_status(self):
        """Get current stock status based on quantity"""
        if self.quantity <= 0:
            return self.StockStatus.OUT_OF_STOCK
        elif self.quantity <= self.minimum_stock:
            return self.StockStatus.LOW_STOCK
        else:
            return self.StockStatus.IN_STOCK

    def update_stock_status(self):
        """Update stock status based on current quantity"""
        self.status = self.stock_status
        self.save(update_fields=["status"])

    def add_stock(self, quantity, user=None, reason=""):
        """Add stock to inventory"""
        if quantity <= 0:
            raise ValueError("Quantity must be positive")

        self.quantity += quantity
        self.last_restocked = timezone.now()
        self.save()

        # Create inventory movement record
        InventoryMovement.objects.create(
            inventory=self,
            user=user,
            movement_type=InventoryMovement.MovementType.ADD,
            quantity=quantity,
            previous_quantity=self.quantity - quantity,
            new_quantity=self.quantity,
            reason=reason or "Stock added",
        )

        self.update_stock_status()
        return self

    def remove_stock(self, quantity, user=None, reason=""):
        """Remove stock from inventory"""
        if quantity <= 0:
            raise ValueError("Quantity must be positive")
        if quantity > self.available_quantity:
            raise ValueError("Insufficient available stock")

        previous_quantity = self.quantity
        self.quantity -= quantity
        self.save()

        # Create inventory movement record
        InventoryMovement.objects.create(
            inventory=self,
            user=user,
            movement_type=InventoryMovement.MovementType.REMOVE,
            quantity=quantity,
            previous_quantity=previous_quantity,
            new_quantity=self.quantity,
            reason=reason or "Stock removed",
        )

        self.update_stock_status()
        return self

    def reserve_stock(self, quantity, user=None, order_id=None):
        """Reserve stock for an order"""
        if quantity <= 0:
            raise ValueError("Quantity must be positive")
        if quantity > self.available_quantity:
            raise ValueError("Insufficient available stock")

        self.reserved_quantity += quantity
        self.save()

        # Create reservation record
        reservation = StockReservation.objects.create(
            inventory=self,
            user=user,
            quantity=quantity,
            order_id=order_id,
            expires_at=timezone.now() + timezone.timedelta(hours=24),
        )

        # Create inventory movement record
        InventoryMovement.objects.create(
            inventory=self,
            user=user,
            movement_type=InventoryMovement.MovementType.RESERVE,
            quantity=quantity,
            previous_quantity=self.quantity,
            new_quantity=self.quantity,
            reason=f"Reserved for order {order_id or 'unknown'}",
        )

        return reservation

    def release_reservation(self, quantity, user=None):
        """Release reserved stock"""
        if quantity <= 0:
            raise ValueError("Quantity must be positive")
        if quantity > self.reserved_quantity:
            raise ValueError("Insufficient reserved quantity")

        self.reserved_quantity -= quantity
        self.save()

        # Create inventory movement record
        InventoryMovement.objects.create(
            inventory=self,
            user=user,
            movement_type=InventoryMovement.MovementType.RELEASE,
            quantity=quantity,
            previous_quantity=self.quantity,
            new_quantity=self.quantity,
            reason="Reservation released",
        )

        return self

    def is_low_stock(self):
        """Check if stock is below minimum threshold"""
        return self.quantity <= self.minimum_stock

    def needs_reorder(self):
        """Check if stock needs reordering"""
        return self.quantity <= self.reorder_point


class InventoryMovement(models.Model):
    """Track all inventory movements"""

    class MovementType(models.TextChoices):
        ADD = "add", _("Stock Added")
        REMOVE = "remove", _("Stock Removed")
        RESERVE = "reserve", _("Stock Reserved")
        RELEASE = "release", _("Reservation Released")
        ADJUSTMENT = "adjustment", _("Manual Adjustment")
        DAMAGE = "damage", _("Damaged Product")
        RETURN = "return", _("Product Returned")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    inventory = models.ForeignKey(
        Inventory,
        on_delete=models.CASCADE,
        related_name="movements"
    )
    user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        related_name="inventory_movements"
    )
    movement_type = models.CharField(
        _("movement type"),
        max_length=20,
        choices=MovementType.choices
    )
    quantity = models.DecimalField(
        _("quantity"),
        max_digits=10,
        decimal_places=2
    )
    previous_quantity = models.DecimalField(
        _("previous quantity"),
        max_digits=10,
        decimal_places=2
    )
    new_quantity = models.DecimalField(
        _("new quantity"),
        max_digits=10,
        decimal_places=2
    )
    reason = models.TextField(_("reason"), blank=True)
    reference_id = models.CharField(
        _("reference ID"),
        max_length=100,
        blank=True,
        help_text="Order ID or other reference"
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    class Meta:
        verbose_name = _("inventory movement")
        verbose_name_plural = _("inventory movements")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["inventory", "-created_at"]),
            models.Index(fields=["movement_type"]),
            models.Index(fields=["user", "-created_at"]),
        ]

    def __str__(self):
        return f"{self.movement_type}: {self.quantity} - {self.inventory.product.name}"


class StockReservation(models.Model):
    """Stock reservations for orders"""

    class Status(models.TextChoices):
        ACTIVE = "active", _("Active")
        FULFILLED = "fulfilled", _("Fulfilled")
        EXPIRED = "expired", _("Expired")
        CANCELLED = "cancelled", _("Cancelled")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    inventory = models.ForeignKey(
        Inventory,
        on_delete=models.CASCADE,
        related_name="reservations"
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="stock_reservations"
    )
    quantity = models.DecimalField(
        _("quantity"),
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)]
    )
    order_id = models.CharField(
        _("order ID"),
        max_length=100,
        blank=True,
        help_text="Reference to the order"
    )
    status = models.CharField(
        _("status"),
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE
    )
    expires_at = models.DateTimeField(_("expires at"))
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        verbose_name = _("stock reservation")
        verbose_name_plural = _("stock reservations")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["inventory", "status"]),
            models.Index(fields=["user", "status"]),
            models.Index(fields=["expires_at"]),
        ]

    def __str__(self):
        return f"Reservation: {self.quantity} of {self.inventory.product.name}"

    def is_expired(self):
        """Check if reservation has expired"""
        return self.expires_at < timezone.now()


class StockAlert(models.Model):
    """Stock alerts for low inventory and other notifications"""

    class AlertType(models.TextChoices):
        LOW_STOCK = "low_stock", _("Low Stock")
        OUT_OF_STOCK = "out_of_stock", _("Out of Stock")
        EXPIRING = "expiring", _("Expiring Soon")
        REORDER = "reorder", _("Needs Reorder")
        OVERSTOCK = "overstock", _("Overstocked")

    class Severity(models.TextChoices):
        INFO = "info", _("Information")
        WARNING = "warning", _("Warning")
        CRITICAL = "critical", _("Critical")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    inventory = models.ForeignKey(
        Inventory,
        on_delete=models.CASCADE,
        related_name="alerts"
    )
    alert_type = models.CharField(
        _("alert type"),
        max_length=20,
        choices=AlertType.choices
    )
    severity = models.CharField(
        _("severity"),
        max_length=20,
        choices=Severity.choices,
        default=Severity.WARNING
    )
    message = models.TextField(_("message"))
    is_resolved = models.BooleanField(_("resolved"), default=False)
    resolved_at = models.DateTimeField(_("resolved at"), null=True, blank=True)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    class Meta:
        verbose_name = _("stock alert")
        verbose_name_plural = _("stock alerts")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["inventory", "-created_at"]),
            models.Index(fields=["is_resolved"]),
            models.Index(fields=["severity"]),
        ]

    def __str__(self):
        return f"{self.alert_type} - {self.inventory.product.name}"

    def resolve(self):
        """Mark alert as resolved"""
        self.is_resolved = True
        self.resolved_at = timezone.now()
        self.save()