from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import User, UserActivityLog


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    """Custom admin for User model"""

    list_display = (
        "email",
        "full_name",
        "role",
        "is_active",
        "is_email_verified",
        "date_joined",
    )
    list_filter = ("role", "is_active", "is_email_verified", "is_staff")
    search_fields = ("email", "full_name", "phone_number")
    ordering = ("-date_joined",)

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        (
            "Personal Info",
            {
                "fields": (
                    "full_name",
                    "phone_number",
                    "profile_picture",
                )
            },
        ),
        (
            "Permissions",
            {
                "fields": (
                    "role",
                    "is_active",
                    "is_email_verified",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        ("Important Dates", {"fields": ("last_login", "date_joined")}),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "password1",
                    "password2",
                    "role",
                ),
            },
        ),
    )

    readonly_fields = ("date_joined", "last_login")

    def get_readonly_fields(self, request, obj=None):
        """Make certain fields read-only when editing"""
        if obj:  # Editing an existing user
            return self.readonly_fields + ("email",)
        return self.readonly_fields


@admin.register(UserActivityLog)
class UserActivityLogAdmin(admin.ModelAdmin):
    """Admin for UserActivityLog"""

    list_display = (
        "user",
        "activity_type",
        "ip_address",
        "created_at",
    )
    list_filter = ("activity_type", "created_at")
    search_fields = ("user__email", "user__full_name")
    readonly_fields = ("created_at", "id")
    ordering = ("-created_at",)

    def has_add_permission(self, request):
        """Prevent manual creation of activity logs"""
        return False

    def has_change_permission(self, request, obj=None):
        """Prevent modification of activity logs"""
        return False

    def has_delete_permission(self, request, obj=None):
        """Optionally prevent deletion of activity logs"""
        return False  # Set to True if you want to allow deletion
