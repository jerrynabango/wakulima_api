import django_filters
from django_filters import rest_framework as filters

from apps.inventory.models import Inventory


class InventoryFilter(filters.FilterSet):
    """Filter set for inventory"""

    product = filters.UUIDFilter(field_name="product__id")
    status = filters.ChoiceFilter(
        choices=[
            ('in_stock', 'In Stock'),
            ('low_stock', 'Low Stock'),
            ('out_of_stock', 'Out of Stock'),
            ('discontinued', 'Discontinued'),
        ],
        field_name="status"
    )
    min_quantity = filters.NumberFilter(field_name="quantity", lookup_expr='gte')
    max_quantity = filters.NumberFilter(field_name="quantity", lookup_expr='lte')
    warehouse_location = filters.CharFilter(field_name="warehouse_location", lookup_expr='icontains')
    is_low_stock = filters.BooleanFilter(method='filter_low_stock')
    needs_reorder = filters.BooleanFilter(method='filter_needs_reorder')
    product_name = filters.CharFilter(field_name="product__name", lookup_expr='icontains')
    farmer = filters.UUIDFilter(field_name="product__farmer__id")

    class Meta:
        model = Inventory
        fields = [
            'product',
            'status',
            'min_quantity',
            'max_quantity',
            'warehouse_location',
            'is_low_stock',
            'needs_reorder',
            'product_name',
            'farmer',
        ]

    def filter_low_stock(self, queryset, name, value):
        if value:
            from django.db.models import F
            return queryset.filter(quantity__lte=F('minimum_stock'))
        return queryset

    def filter_needs_reorder(self, queryset, name, value):
        if value:
            from django.db.models import F
            return queryset.filter(quantity__lte=F('reorder_point'))
        return queryset