import os
import uuid

from django.conf import settings
from django.core.validators import (
    MaxValueValidator,
    MinValueValidator,
    RegexValidator,
)
from django.db import models
from django.utils import timezone
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import User


def product_image_path(instance, filename):
    """Generate file path for product images"""
    ext = filename.split(".")[-1]
    filename = f"{instance.product.id}_{uuid.uuid4().hex}.{ext}"
    return os.path.join("products", str(instance.product.id), filename)


class Category(models.Model):
    """Product category model"""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(_("name"), max_length=100, unique=True)
    slug = models.SlugField(
        _("slug"),
        max_length=120,
        unique=True,
        db_index=True,
        help_text="URL-friendly identifier for the category"
    )
    description = models.TextField(_("description"), blank=True)
    image = models.ImageField(
        _("category image"),
        upload_to="categories/",
        null=True,
        blank=True
    )
    parent = models.ForeignKey(
        'self',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='subcategories'
    )
    is_active = models.BooleanField(_("active"), default=True)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        verbose_name = _("category")
        verbose_name_plural = _("categories")
        ordering = ["name"]
        indexes = [
            models.Index(fields=["name", "slug"]),
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        """Auto-generate slug from name if not provided"""
        if not self.slug:
            base_slug = slugify(self.name)
            slug = base_slug
            counter = 1
            # Ensure uniqueness
            while Category.objects.filter(slug=slug).exclude(id=self.id).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)


class Product(models.Model):
    """Product model for farmers"""

    class Unit(models.TextChoices):
        KG = "kg", _("Kilogram")
        GRAM = "g", _("Gram")
        LITRE = "L", _("Litre")
        ML = "ml", _("Millilitre")
        PIECE = "pc", _("Piece")
        DOZEN = "dz", _("Dozen")
        BUNCH = "bunch", _("Bunch")
        BOX = "box", _("Box")
        BAG = "bag", _("Bag")
        SACK = "sack", _("Sack")
        TONNE = "tonne", _("Tonne")

    class Status(models.TextChoices):
        ACTIVE = "active", _("Active")
        OUT_OF_STOCK = "out_of_stock", _("Out of Stock")
        DISCONTINUED = "discontinued", _("Discontinued")
        PENDING = "pending", _("Pending Approval")

    class QualityGrade(models.TextChoices):
        """Product quality grades"""
        PREMIUM = "premium", _("Premium")
        STANDARD = "standard", _("Standard")
        ECONOMY = "economy", _("Economy")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    farmer = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        limit_choices_to={"role": User.Role.FARMER},
        related_name="products"
    )
    name = models.CharField(
        _("product name"),
        max_length=255,
        db_index=True
    )
    slug = models.SlugField(
        _("slug"),
        max_length=280,  # 255 + extra for uniqueness
        unique=True,
        db_index=True,
        help_text="URL-friendly identifier for the product"
    )
    description = models.TextField(_("description"))
    short_description = models.CharField(
        _("short description"), max_length=255, blank=True
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.SET_NULL,
        null=True,
        related_name="products"
    )
    price = models.DecimalField(
        _("price"),
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0.01)]
    )
    compare_price = models.DecimalField(
        _("compare price"),
        max_digits=10,
        decimal_places=2,
        blank=True,
        null=True,
        help_text="Original price for discount display"
    )
    unit = models.CharField(_("unit"), max_length=10, choices=Unit.choices)
    quantity = models.DecimalField(
        _("quantity"),
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)]
    )
    minimum_stock = models.DecimalField(
        _("minimum stock"),
        max_digits=10,
        decimal_places=2,
        default=0,
        help_text="Alert when stock falls below this level"
    )
    minimum_order_quantity = models.DecimalField(
        _("minimum order quantity"),
        max_digits=10,
        decimal_places=2,
        default=1,
        validators=[MinValueValidator(0.01)]
    )
    status = models.CharField(
        _("status"),
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING
    )
    images = models.ManyToManyField(
        'ProductImage',
        related_name="products",
        blank=True
    )
    is_organic = models.BooleanField(_("organic"), default=False)
    is_locally_sourced = models.BooleanField(_("locally sourced"), default=True)
    quality_grade = models.CharField(
        _("quality grade"),
        max_length=20,
        choices=QualityGrade.choices,
        default=QualityGrade.STANDARD
    )
    origin = models.CharField(
        _("origin"),
        max_length=200,
        blank=True,
        help_text="Farm or region of origin"
    )
    harvest_date = models.DateField(_("harvest date"), null=True, blank=True)
    expiry_date = models.DateField(_("expiry date"), null=True, blank=True)
    is_featured = models.BooleanField(_("featured"), default=False)
    views_count = models.PositiveIntegerField(_("views"), default=0)
    orders_count = models.PositiveIntegerField(_("orders count"), default=0)
    average_rating = models.DecimalField(
        _("average rating"),
        max_digits=3,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(5)]
    )
    # SEO fields
    meta_title = models.CharField(_("meta title"), max_length=200, blank=True)
    meta_description = models.TextField(
        _("meta description"), max_length=500, blank=True
    )
    meta_keywords = models.CharField(
        _("meta keywords"), max_length=200, blank=True
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)
    published_at = models.DateTimeField(
        _("published at"), blank=True, null=True
    )

    class Meta:
        verbose_name = _("product")
        verbose_name_plural = _("products")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["farmer", "status"]),
            models.Index(fields=["category", "status"]),
            models.Index(fields=["is_featured", "status"]),
            models.Index(fields=["name"]),
            models.Index(fields=["slug"]),
            models.Index(fields=["price"]),
            models.Index(fields=["-created_at"]),
        ]

    def __str__(self):
        return f"{self.name} - {self.farmer.full_name}"

    def save(self, *args, **kwargs):
        """Auto-generate slug and update status based on stock"""
        # Generate slug if not provided
        if not self.slug:
            base_slug = slugify(self.name)
            slug = base_slug
            counter = 1
            # Ensure uniqueness
            while Product.objects.filter(slug=slug).exclude(id=self.id).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug

        # Auto-update status based on stock
        if self.quantity <= 0 and self.status == self.Status.ACTIVE:
            self.status = self.Status.OUT_OF_STOCK
        elif self.quantity > 0 and self.status == self.Status.OUT_OF_STOCK:
            self.status = self.Status.ACTIVE

        # Set published_at when status changes to active
        if self.status == self.Status.ACTIVE and not self.published_at:
            self.published_at = timezone.now()

        super().save(*args, **kwargs)

    @property
    def is_in_stock(self):
        """Check if product is in stock"""
        return self.quantity > 0 and self.status == self.Status.ACTIVE

    @property
    def is_available(self):
        """Check if product is available for sale"""
        return self.is_in_stock and self.status == self.Status.ACTIVE

    @property
    def is_low_stock(self):
        """Check if product is low on stock"""
        return self.quantity <= self.minimum_stock

    @property
    def discount_percentage(self):
        """Calculate discount percentage"""
        if self.compare_price and self.compare_price > self.price:
            return round(
                ((self.compare_price - self.price) / self.compare_price) * 100,
                2,
            )
        return 0

    @property
    def stock_status(self):
        """Return stock status message"""
        if self.quantity <= 0:
            return "out_of_stock"
        elif self.quantity <= self.minimum_stock:
            return "low_stock"
        return "in_stock"


class ProductImage(models.Model):
    """Product images model"""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="product_images"
    )
    image = models.ImageField(
        _("image"),
        upload_to=product_image_path
    )
    alt_text = models.CharField(_("alt text"), max_length=200, blank=True)
    is_primary = models.BooleanField(_("primary image"), default=False)
    order = models.PositiveIntegerField(_("order"), default=0)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    class Meta:
        verbose_name = _("product image")
        verbose_name_plural = _("product images")
        ordering = ["order", "-is_primary", "created_at"]
        indexes = [
            models.Index(fields=["product", "is_primary"]),
        ]

    def __str__(self):
        return f"Image for {self.product.name}"

    def save(self, *args, **kwargs):
        """Ensure only one primary image per product"""
        # If this image is being set as primary
        if self.is_primary:
            # Set all other images of this product to not primary
            ProductImage.objects.filter(
                product=self.product, is_primary=True
            ).exclude(id=self.id).update(is_primary=False)
        else:
            # If no primary exists, make this the primary
            if not ProductImage.objects.filter(
                product=self.product, is_primary=True
            ).exists():
                self.is_primary = True

        super().save(*args, **kwargs)


class InventoryHistory(models.Model):
    """Track inventory changes"""

    class ChangeType(models.TextChoices):
        ADD = "add", _("Stock Added")
        REMOVE = "remove", _("Stock Removed")
        ORDER = "order", _("Order Placed")
        RETURN = "return", _("Product Returned")
        ADJUSTMENT = "adjustment", _("Manual Adjustment")
        DAMAGE = "damage", _("Damaged Product")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="inventory_history"
    )
    user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        related_name="inventory_changes",
    )
    change_type = models.CharField(
        _("change type"), max_length=20, choices=ChangeType.choices
    )
    quantity_change = models.DecimalField(
        _("quantity change"), max_digits=10, decimal_places=2
    )
    previous_quantity = models.DecimalField(
        _("previous quantity"), max_digits=10, decimal_places=2
    )
    new_quantity = models.DecimalField(
        _("new quantity"), max_digits=10, decimal_places=2
    )
    reason = models.TextField(_("reason"), blank=True)
    reference_id = models.CharField(
        _("reference ID"),
        max_length=100,
        blank=True,
        help_text="Order ID or other reference",
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    class Meta:
        verbose_name = _("inventory history")
        verbose_name_plural = _("inventory histories")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["product", "-created_at"]),
            models.Index(fields=["change_type"]),
        ]

    def __str__(self):
        return f"{self.change_type}: {self.quantity_change} of {self.product.name}"


class ProductReview(models.Model):
    """Product reviews and ratings"""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="reviews"
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="product_reviews"
    )
    rating = models.PositiveSmallIntegerField(
        _("rating"),
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    title = models.CharField(_("review title"), max_length=200, blank=True)
    comment = models.TextField(_("comment"), blank=True)
    is_verified_purchase = models.BooleanField(_("verified purchase"), default=False)
    is_approved = models.BooleanField(_("approved"), default=True)
    helpful_count = models.PositiveIntegerField(_("helpful votes"), default=0)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        verbose_name = _("product review")
        verbose_name_plural = _("product reviews")
        ordering = ["-created_at"]
        unique_together = [["product", "user"]]
        indexes = [
            models.Index(fields=["product", "-created_at"]),
            models.Index(fields=["user", "-created_at"]),
        ]

    def __str__(self):
        return f"{self.user.email} - {self.product.name} - {self.rating}★"


class Wishlist(models.Model):
    """User wishlist for products"""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="wishlist"
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="wishlisted_by"
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    class Meta:
        verbose_name = _("wishlist item")
        verbose_name_plural = _("wishlist items")
        ordering = ["-created_at"]
        unique_together = [["user", "product"]]

    def __str__(self):
        return f"{self.user.email} - {self.product.name}"
