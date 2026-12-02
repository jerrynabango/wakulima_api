import os
import uuid
from typing import Tuple, Optional, TYPE_CHECKING

from django.contrib.auth.models import (
    AbstractBaseUser,
    BaseUserManager,
    PermissionsMixin,
)
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
import logging

logger = logging.getLogger(__name__)


def profile_picture_path(instance, filename):
    """Generate file path for profile pictures"""
    ext = filename.split(".")[-1]
    filename = f"{instance.id}_{uuid.uuid4().hex}.{ext}"
    return os.path.join("profile_pictures", filename)


class UserManager(BaseUserManager):
    """Custom user manager for the User model"""

    def create_user(self, email, password=None, **extra_fields):
        """Create and save a regular user"""
        if not email:
            raise ValueError(_("The Email field must be set"))
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        """Create and save a superuser"""
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)

        if extra_fields.get("is_staff") is not True:
            raise ValueError(_("Superuser must have is_staff=True."))
        if extra_fields.get("is_superuser") is not True:
            raise ValueError(_("Superuser must have is_superuser=True."))

        return self.create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """Custom User model with email as the unique identifier"""

    class Role(models.TextChoices):
        FARMER = "farmer", _("Farmer")
        BUYER = "buyer", _("Buyer")
        ADMIN = "admin", _("Administrator")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(
        _("email address"),
        unique=True,
        error_messages={"unique": _("A user with that email already exists.")},
    )
    phone_number = models.CharField(
        max_length=15,
        validators=[
            RegexValidator(
                regex=r"^\+?1?\d{9,15}$",
                message=_("Phone number must be entered in the format: +999999999. Up to 15 digits allowed."),
            )
        ],
        unique=True,
        error_messages={"unique": _("A user with that phone number already exists.")},
    )
    full_name = models.CharField(_("full name"), max_length=255)
    role = models.CharField(
        _("role"), max_length=10, choices=Role.choices, default=Role.BUYER
    )
    profile_picture = models.ImageField(
        _("profile picture"),
        upload_to=profile_picture_path,
        null=True,
        blank=True,
    )
    is_active = models.BooleanField(_("active"), default=True)
    is_staff = models.BooleanField(_("staff status"), default=False)
    is_email_verified = models.BooleanField(_("email verified"), default=False)
    is_phone_verified = models.BooleanField(_("phone verified"), default=False)
    date_joined = models.DateTimeField(_("date joined"), default=timezone.now)
    last_login = models.DateTimeField(_("last login"), null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    # OTP fields
    otp_code = models.CharField(max_length=6, null=True, blank=True)
    otp_purpose = models.CharField(max_length=20, null=True, blank=True)
    otp_expires_at = models.DateTimeField(null=True, blank=True)
    otp_attempts = models.IntegerField(default=0)
    otp_last_request_at = models.DateTimeField(null=True, blank=True)

    # Farmer-specific fields (only for farmers)
    farm_name = models.CharField(max_length=255, blank=True)
    farm_location = models.CharField(max_length=255, blank=True)
    farm_size = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    farm_description = models.TextField(blank=True)
    is_farmer_approved = models.BooleanField(default=False)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name", "phone_number"]

    class Meta:
        verbose_name = _("user")
        verbose_name_plural = _("users")
        indexes = [
            models.Index(fields=["email"]),
            models.Index(fields=["phone_number"]),
            models.Index(fields=["role"]),
        ]

    def __str__(self):
        return self.email

    def get_full_name(self):
        return self.full_name

    def get_short_name(self):
        return self.full_name.split()[0] if self.full_name else self.email

    def delete_profile_picture(self):
        """Delete the user's profile picture"""
        if self.profile_picture:
            # Delete the file from storage
            if self.profile_picture.storage.exists(self.profile_picture.name):
                self.profile_picture.storage.delete(self.profile_picture.name)
            self.profile_picture = None
            self.save(update_fields=["profile_picture"])
            return True
        return False

    def can_request_otp(self) -> Tuple[bool, str]:
        """Check if user can request a new OTP (max 3 attempts, wait 1 hour)"""
        if self.otp_attempts >= 3:
            if self.otp_last_request_at:
                one_hour_ago = timezone.now() - timezone.timedelta(hours=1)
                if self.otp_last_request_at > one_hour_ago:
                    time_diff = (timezone.now() - self.otp_last_request_at).seconds
                    wait_minutes = 60 - (time_diff // 60)
                    return (
                        False,
                        f"Too many attempts. Please wait {wait_minutes} minutes",
                    )
        return True, "OK"

    def reset_otp_attempts(self) -> None:
        """Reset OTP attempts after successful verification"""
        self.otp_attempts = 0
        self.otp_code = None
        self.otp_purpose = None
        self.otp_expires_at = None
        self.save(
            update_fields=[
                "otp_attempts",
                "otp_code",
                "otp_purpose",
                "otp_expires_at",
            ]
        )


class UserActivityLog(models.Model):
    """Log user activities for audit purposes"""

    class ActivityType(models.TextChoices):
        LOGIN = "login", _("Login")
        LOGOUT = "logout", _("Logout")
        PASSWORD_CHANGE = "password_change", _("Password Change")
        PASSWORD_RESET = "password_reset", _("Password Reset")
        PROFILE_UPDATE = "profile_update", _("Profile Update")
        PROFILE_PICTURE_UPLOAD = "profile_picture_upload", _(
            "Profile Picture Upload"
        )
        PROFILE_PICTURE_DELETE = "profile_picture_delete", _(
            "Profile Picture Delete"
        )
        EMAIL_VERIFICATION = "email_verification", _("Email Verification")
        FARMER_REQUEST = "farmer_request", _("Farmer Upgrade Request")
        FARMER_UPGRADED = "farmer_upgraded", _("Farmer Upgraded")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="activity_logs"
    )
    activity_type = models.CharField(
        max_length=30, choices=ActivityType.choices
    )
    ip_address = models.GenericIPAddressField(blank=True, null=True)
    user_agent = models.TextField(blank=True)
    details = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = _("user activity log")
        verbose_name_plural = _("user activity logs")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "created_at"]),
            models.Index(fields=["activity_type"]),
        ]

    def __str__(self):
        return f"{self.user.email} - {self.activity_type} - {self.created_at}"
