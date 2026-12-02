import logging
from typing import Dict, List, Optional, Tuple

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.products.models import Category, Product, ProductImage, ProductReview

logger = logging.getLogger(__name__)


class ProductService:
    """Service class for product operations"""

    @staticmethod
    def get_products_for_user(user=None, filters=None):
        """
        Get products based on user role and filters
        """
        queryset = Product.objects.select_related('farmer', 'category')

        # If user is a farmer, show only their products
        if user and hasattr(user, 'role') and user.role == 'farmer':
            queryset = queryset.filter(farmer=user)

        # Apply filters
        if filters:
            if filters.get('featured'):
                queryset = queryset.filter(is_featured=True)

            if filters.get('category'):
                queryset = queryset.filter(category_id=filters['category'])

            if filters.get('min_price'):
                queryset = queryset.filter(price__gte=filters['min_price'])

            if filters.get('max_price'):
                queryset = queryset.filter(price__lte=filters['max_price'])

            if filters.get('is_organic') is not None:
                queryset = queryset.filter(is_organic=filters['is_organic'])

            if filters.get('quality_grade'):
                queryset = queryset.filter(quality_grade=filters['quality_grade'])

        # Only show active products for non-farmers
        if not user or (hasattr(user, 'role') and user.role != 'farmer'):
            queryset = queryset.filter(status=Product.Status.ACTIVE)

        return queryset

    @staticmethod
    def get_featured_products(limit=10):
        """Get featured products"""
        return Product.objects.filter(
            status=Product.Status.ACTIVE,
            is_featured=True
        ).select_related('farmer', 'category')[:limit]

    @staticmethod
    def get_related_products(product, limit=10):
        """Get products related to a product by category"""
        return Product.objects.filter(
            category=product.category,
            status=Product.Status.ACTIVE
        ).exclude(
            id=product.id
        ).select_related('farmer', 'category')[:limit]

    @staticmethod
    def increment_view_count(product):
        """Increment product view count"""
        product.views_count += 1
        product.save(update_fields=['views_count'])
        return product

    @staticmethod
    @transaction.atomic
    def create_product(user, product_data, image_files=None):
        """
        Create a new product
        """
        try:
            # Validate farmer role
            if user.role != 'farmer' and not user.is_admin_user:
                raise PermissionDenied("Only farmers can create products")

            # Create product
            product = Product(
                farmer=user,
                name=product_data.get('name'),
                description=product_data.get('description'),
                short_description=product_data.get('short_description', ''),
                category_id=product_data.get('category'),
                price=product_data.get('price'),
                unit=product_data.get('unit'),
                quantity=product_data.get('quantity', 0),
                minimum_order_quantity=product_data.get('minimum_order_quantity', 1),
                is_organic=product_data.get('is_organic', False),
                is_locally_sourced=product_data.get('is_locally_sourced', True),
                quality_grade=product_data.get('quality_grade', Product.QualityGrade.STANDARD),
                harvest_date=product_data.get('harvest_date'),
                expiry_date=product_data.get('expiry_date'),
                status=Product.Status.PENDING,
            )
            product.full_clean()
            product.save()

            # Handle images if provided
            if image_files:
                for index, image_file in enumerate(image_files):
                    is_primary = index == 0
                    ProductImage.objects.create(
                        product=product,
                        image=image_file,
                        is_primary=is_primary,
                        order=index
                    )

            logger.info(f"Product {product.name} created by farmer {user.email}")

            return product

        except ValidationError as e:
            logger.error(f"Validation error creating product: {str(e)}")
            raise
        except Exception as e:
            logger.error(f"Error creating product: {str(e)}")
            raise

    @staticmethod
    @transaction.atomic
    def update_product(product, user, update_data):
        """
        Update an existing product
        """
        try:
            # Check permissions
            if not user.is_admin_user and product.farmer != user:
                raise PermissionDenied("You do not have permission to update this product")

            # Update fields
            fields_to_update = [
                'name', 'description', 'short_description', 'category',
                'price', 'unit', 'minimum_order_quantity', 'is_organic',
                'is_locally_sourced', 'quality_grade', 'harvest_date',
                'expiry_date'
            ]

            for field in fields_to_update:
                if field in update_data:
                    setattr(product, field, update_data[field])

            # Handle status updates
            if 'status' in update_data:
                if not user.is_admin_user and product.farmer != user:
                    raise PermissionDenied("Only admins can change product status")
                product.status = update_data['status']

            # Handle stock updates
            if 'quantity' in update_data:
                old_quantity = product.quantity
                new_quantity = update_data['quantity']
                if new_quantity != old_quantity:
                    product.quantity = new_quantity
                    # Log inventory change using the log_inventory_change method
                    ProductService.log_inventory_change(
                        product=product,
                        user=user,
                        change_type='adjustment',
                        quantity_change=new_quantity - old_quantity,
                        previous_quantity=old_quantity,
                        new_quantity=new_quantity,
                        reason='Product update'
                    )

            product.full_clean()
            product.save()

            # Update product rating if needed
            if 'average_rating' in update_data:
                ProductService.update_product_rating(product)

            logger.info(f"Product {product.name} updated by {user.email}")

            return product

        except ValidationError as e:
            logger.error(f"Validation error updating product: {str(e)}")
            raise
        except Exception as e:
            logger.error(f"Error updating product: {str(e)}")
            raise

    @staticmethod
    @transaction.atomic
    def delete_product(product, user):
        """
        Soft delete product (mark as discontinued)
        """
        try:
            if not user.is_admin_user and product.farmer != user:
                raise PermissionDenied("You do not have permission to delete this product")

            product.status = Product.Status.DISCONTINUED
            product.save()

            logger.info(f"Product {product.name} deleted by {user.email}")

            return {"success": True, "message": "Product deleted successfully"}

        except Exception as e:
            logger.error(f"Error deleting product: {str(e)}")
            return {"success": False, "message": str(e)}

    @staticmethod
    def update_product_rating(product):
        """Update product average rating"""
        from apps.products.models import ProductReview

        avg_rating = ProductReview.objects.filter(
            product=product,
            is_approved=True
        ).aggregate(
            avg=Avg('rating')
        )['avg']

        product.average_rating = avg_rating or 0
        product.save(update_fields=['average_rating'])

        return product

    @staticmethod
    def log_inventory_change(product, user, change_type, quantity_change,
                            previous_quantity, new_quantity, reason=""):
        """Log an inventory change"""
        from apps.products.models import InventoryHistory

        try:
            InventoryHistory.objects.create(
                product=product,
                user=user,
                change_type=change_type,
                quantity_change=quantity_change,
                previous_quantity=previous_quantity,
                new_quantity=new_quantity,
                reason=reason
            )
            return {"success": True}
        except Exception as e:
            logger.error(f"Error logging inventory change: {str(e)}")
            return {"success": False, "message": str(e)}


class CategoryService:
    """Service class for category operations"""

    @staticmethod
    def get_active_categories(parent_id=None):
        """Get active categories, optionally filtered by parent"""
        queryset = Category.objects.filter(is_active=True)

        if parent_id:
            queryset = queryset.filter(parent_id=parent_id)
        else:
            queryset = queryset.filter(parent__isnull=True)

        return queryset

    @staticmethod
    @transaction.atomic
    def create_category(data, user):
        """
        Create a new category
        """
        try:
            if not user.is_admin_user:
                raise PermissionDenied("Only admins can create categories")

            category = Category(
                name=data.get('name'),
                description=data.get('description', ''),
                parent_id=data.get('parent'),
                is_active=data.get('is_active', True),
            )
            category.full_clean()
            category.save()

            logger.info(f"Category {category.name} created by admin {user.email}")

            return category

        except ValidationError as e:
            logger.error(f"Validation error creating category: {str(e)}")
            raise
        except Exception as e:
            logger.error(f"Error creating category: {str(e)}")
            raise

    @staticmethod
    @transaction.atomic
    def update_category(category, data):
        """
        Update an existing category
        """
        try:
            fields_to_update = ['name', 'description', 'parent', 'is_active']

            for field in fields_to_update:
                if field in data:
                    setattr(category, field, data[field])

            category.full_clean()
            category.save()

            logger.info(f"Category {category.name} updated")

            return category

        except ValidationError as e:
            logger.error(f"Validation error updating category: {str(e)}")
            raise
        except Exception as e:
            logger.error(f"Error updating category: {str(e)}")
            raise

    @staticmethod
    @transaction.atomic
    def delete_category(category):
        """
        Soft delete category
        """
        try:
            category.is_active = False
            category.save()

            logger.info(f"Category {category.name} deleted")

            return {"success": True, "message": "Category deleted successfully"}

        except Exception as e:
            logger.error(f"Error deleting category: {str(e)}")
            return {"success": False, "message": str(e)}


class ReviewService:
    """Service class for product reviews"""

    @staticmethod
    def get_product_reviews(product_id, approved_only=True):
        """Get reviews for a product"""
        from apps.products.models import ProductReview

        queryset = ProductReview.objects.filter(product_id=product_id)

        if approved_only:
            queryset = queryset.filter(is_approved=True)

        return queryset.select_related('user')

    @staticmethod
    @transaction.atomic
    def create_review(user, product_id, review_data):
        """
        Create a new product review
        """
        from apps.products.models import ProductReview

        try:
            # Check if user has already reviewed this product
            existing_review = ProductReview.objects.filter(
                product_id=product_id,
                user=user
            ).first()

            if existing_review:
                return {
                    "success": False,
                    "errors": {"non_field_errors": ["You have already reviewed this product"]}
                }

            # Create review
            review = ProductReview(
                product_id=product_id,
                user=user,
                rating=review_data.get('rating'),
                comment=review_data.get('comment', ''),
                is_verified_purchase=review_data.get('is_verified_purchase', False),
                is_approved=True,  # Auto-approve for now
            )
            review.full_clean()
            review.save()

            # Update product average rating
            product = review.product
            ProductService.update_product_rating(product)

            logger.info(f"Review created by {user.email} for product {review.product.name}")

            return {"success": True, "review": review}

        except ValidationError as e:
            logger.error(f"Validation error creating review: {str(e)}")
            return {"success": False, "errors": e.message_dict}
        except Exception as e:
            logger.error(f"Error creating review: {str(e)}")
            return {"success": False, "errors": {"error": str(e)}}


class InventoryService:
    """Service class for inventory operations"""

    @staticmethod
    def get_inventory_history(user, limit=100):
        """Get inventory history for user's products"""
        from apps.products.models import InventoryHistory

        queryset = InventoryHistory.objects.filter(
            product__farmer=user
        ).select_related('product', 'user')

        return queryset[:limit]

    @staticmethod
    @transaction.atomic
    def update_stock(product, user, new_quantity, reason=""):
        """
        Update product stock quantity
        """
        from apps.products.models import InventoryHistory

        try:
            if new_quantity < 0:
                return {"success": False, "message": "Quantity cannot be negative"}

            old_quantity = product.quantity
            quantity_change = new_quantity - old_quantity

            if quantity_change == 0:
                return {"success": True, "message": "No change in quantity"}

            # Update product quantity
            product.quantity = new_quantity
            product.save(update_fields=['quantity'])

            # Log inventory change
            InventoryHistory.objects.create(
                product=product,
                user=user,
                change_type=InventoryHistory.ChangeType.ADJUSTMENT,
                quantity_change=quantity_change,
                previous_quantity=old_quantity,
                new_quantity=new_quantity,
                reason=reason or "Manual stock update"
            )

            # Update inventory status if inventory app is available
            try:
                from apps.inventory.models import Inventory
                inventory = Inventory.objects.get(product=product)
                inventory.quantity = new_quantity
                inventory.update_stock_status()
            except ImportError:
                pass
            except Inventory.DoesNotExist:
                pass

            logger.info(f"Stock updated for product {product.name} by {user.email}: {old_quantity} -> {new_quantity}")

            return {
                "success": True,
                "message": f"Stock updated from {old_quantity} to {new_quantity}",
                "product": product
            }

        except Exception as e:
            logger.error(f"Error updating stock: {str(e)}")
            return {"success": False, "message": str(e)}