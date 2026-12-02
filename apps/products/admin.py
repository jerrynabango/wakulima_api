from django.contrib import admin
from django.utils.html import format_html

from apps.products.models import (
    Category,
    InventoryHistory,
    Product,
    ProductImage,
    ProductReview,
)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "parent", "is_active", "created_at")
    list_filter = ("is_active", "parent")
    search_fields = ("name", "description")
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "farmer",
        "category",
        "price",
        "quantity",
        "status",
        "is_available_display",
        "created_at",
    )
    list_filter = (
        "status",
        "is_organic",
        "category",
        "quality_grade",
    )
    search_fields = (
        "name",
        "description",
        "short_description",
        "farmer__email",
        "farmer__full_name",
    )
    readonly_fields = (
        "id",
        "views_count",
        "orders_count",
        "average_rating",
        "created_at",
        "updated_at",
    )
    list_editable = ("price", "quantity", "status")

    fieldsets = (
        (
            "Basic Information",
            {
                "fields": (
                    "name",
                    "description",
                    "short_description",
                    "category",
                    "farmer",
                )
            },
        ),
        (
            "Pricing & Unit",
            {
                "fields": (
                    "price",
                    "unit",
                    "minimum_order_quantity",
                )
            },
        ),
        (
            "Inventory",
            {
                "fields": (
                    "quantity",
                )
            },
        ),
        (
            "Quality & Origin",
            {
                "fields": (
                    "quality_grade",
                    "is_organic",
                    "is_locally_sourced",
                    "harvest_date",
                    "expiry_date",
                )
            },
        ),
        (
            "Status & Visibility",
            {
                "fields": (
                    "status",
                    "is_featured",
                    "views_count",
                    "orders_count",
                    "average_rating",
                )
            },
        ),
        (
            "Timestamps",
            {"fields": ("created_at", "updated_at")},
        ),
    )

    def is_available_display(self, obj):
        """Display if product is available"""
        return obj.is_available
    is_available_display.boolean = True
    is_available_display.short_description = "Available"


@admin.register(ProductImage)
class ProductImageAdmin(admin.ModelAdmin):
    list_display = ("product", "is_primary", "order", "created_at")
    list_filter = ("is_primary",)
    search_fields = ("product__name", "caption")
    readonly_fields = ("id", "created_at")


@admin.register(ProductReview)
class ProductReviewAdmin(admin.ModelAdmin):
    list_display = (
        "product",
        "user",
        "rating",
        "comment_preview",
        "is_approved",
        "created_at",
    )
    list_filter = ("rating", "is_approved", "is_verified_purchase")
    search_fields = ("product__name", "user__email", "comment")
    list_editable = ("is_approved",)
    readonly_fields = ("id", "created_at", "updated_at")

    def comment_preview(self, obj):
        """Preview of comment"""
        if obj.comment:
            return obj.comment[:50] + "..." if len(obj.comment) > 50 else obj.comment
        return "-"
    comment_preview.short_description = "Comment"


@admin.register(InventoryHistory)
class InventoryHistoryAdmin(admin.ModelAdmin):
    list_display = (
        "product",
        "change_type",
        "quantity_change",
        "user",
        "created_at",
    )
    list_filter = ("change_type", "created_at")
    search_fields = ("product__name", "user__email", "reason")
    readonly_fields = ("id", "created_at")