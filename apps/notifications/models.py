import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import User

from .choices import (
    EmailTemplateType,
    NotificationCategory,
    NotificationPriority,
    NotificationType,
    SMSTemplateType,
)


class Notification(models.Model):
    """Store all notifications sent to users"""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="notifications"
    )

    # Notification details
    notification_type = models.CharField(
        _("type"), max_length=20, choices=NotificationType.choices
    )
    category = models.CharField(
        _("category"), max_length=20, choices=NotificationCategory.choices
    )
    priority = models.CharField(
        _("priority"),
        max_length=10,
        choices=NotificationPriority.choices,
        default=NotificationPriority.NORMAL,
    )

    # Content
    title = models.CharField(_("title"), max_length=200)
    message = models.TextField(_("message"))
    html_content = models.TextField(_("HTML content"), blank=True)

    # Status
    sent = models.BooleanField(_("sent"), default=False)
    sent_at = models.DateTimeField(_("sent at"), blank=True, null=True)
    delivered = models.BooleanField(_("delivered"), default=False)
    delivered_at = models.DateTimeField(
        _("delivered at"), blank=True, null=True
    )
    read = models.BooleanField(_("read"), default=False)
    read_at = models.DateTimeField(_("read at"), blank=True, null=True)

    # Error handling
    error_message = models.TextField(_("error message"), blank=True)
    retry_count = models.PositiveSmallIntegerField(_("retry count"), default=0)

    # Metadata
    template_type = models.CharField(
        _("template type"), max_length=50, blank=True
    )
    reference_id = models.CharField(
        _("reference ID"),
        max_length=100,
        blank=True,
        help_text="Order ID, Payment ID, etc.",
    )
    metadata = models.JSONField(_("metadata"), default=dict, blank=True)

    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        verbose_name = _("notification")
        verbose_name_plural = _("notifications")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "-created_at"]),
            models.Index(fields=["sent", "created_at"]),
            models.Index(fields=["notification_type", "category"]),
        ]

    def __str__(self):
        return f"{self.notification_type} to {self.user.email}: {self.title[:50]}"

    def mark_as_sent(self):
        """Mark notification as sent"""
        self.sent = True
        self.sent_at = timezone.now()
        self.save()

    def mark_as_delivered(self):
        """Mark notification as delivered"""
        self.delivered = True
        self.delivered_at = timezone.now()
        self.save()

    def mark_as_read(self):
        """Mark notification as read"""
        self.read = True
        self.read_at = timezone.now()
        self.save()

    def mark_as_failed(self, error_message=""):
        """Mark notification as failed"""
        self.error_message = error_message
        self.retry_count += 1
        self.save()


class EmailLog(models.Model):
    """Log all emails sent through the system"""

    class EmailStatus(models.TextChoices):
        PENDING = "pending", _("Pending")
        SENT = "sent", _("Sent")
        DELIVERED = "delivered", _("Delivered")
        FAILED = "failed", _("Failed")
        BOUNCED = "bounced", _("Bounced")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="emails"
    )
    notification = models.ForeignKey(
        Notification,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="email_logs"
    )

    # Email details
    to_email = models.EmailField(_("to email"))
    from_email = models.EmailField(_("from email"), default=settings.DEFAULT_FROM_EMAIL)
    subject = models.CharField(_("subject"), max_length=255)
    html_content = models.TextField(_("HTML content"), blank=True)
    text_content = models.TextField(_("text content"), blank=True)

    # Template information
    template_type = models.CharField(
        _("template type"),
        max_length=50,
        choices=EmailTemplateType.choices,
        blank=True
    )
    template_data = models.JSONField(
        _("template data"),
        default=dict,
        blank=True
    )

    # Status and tracking
    status = models.CharField(
        _("status"),
        max_length=20,
        choices=EmailStatus.choices,
        default=EmailStatus.PENDING
    )
    message_id = models.CharField(
        _("message ID"),
        max_length=255,
        blank=True,
        help_text="Email service provider message ID"
    )

    # Delivery information
    sent_at = models.DateTimeField(_("sent at"), null=True, blank=True)
    delivered_at = models.DateTimeField(_("delivered at"), null=True, blank=True)
    opened_at = models.DateTimeField(_("opened at"), null=True, blank=True)
    clicked_at = models.DateTimeField(_("clicked at"), null=True, blank=True)

    # Error handling
    error_message = models.TextField(_("error message"), blank=True)
    retry_count = models.PositiveSmallIntegerField(_("retry count"), default=0)

    # Metadata
    ip_address = models.GenericIPAddressField(
        _("IP address"), blank=True, null=True
    )
    user_agent = models.TextField(_("user agent"), blank=True)
    metadata = models.JSONField(_("metadata"), default=dict, blank=True)

    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        verbose_name = _("email log")
        verbose_name_plural = _("email logs")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["to_email", "-created_at"]),
            models.Index(fields=["status", "created_at"]),
            models.Index(fields=["message_id"]),
            models.Index(fields=["template_type"]),
        ]

    def __str__(self):
        return f"Email to {self.to_email}: {self.subject[:50]}"

    def mark_as_sent(self, message_id=None):
        """Mark email as sent"""
        self.status = self.EmailStatus.SENT
        self.sent_at = timezone.now()
        if message_id:
            self.message_id = message_id
        self.save()

    def mark_as_delivered(self):
        """Mark email as delivered"""
        self.status = self.EmailStatus.DELIVERED
        self.delivered_at = timezone.now()
        self.save()

    def mark_as_opened(self):
        """Mark email as opened"""
        self.opened_at = timezone.now()
        self.save()

    def mark_as_clicked(self):
        """Mark email as clicked"""
        self.clicked_at = timezone.now()
        self.save()

    def mark_as_failed(self, error_message=""):
        """Mark email as failed"""
        self.status = self.EmailStatus.FAILED
        self.error_message = error_message
        self.retry_count += 1
        self.save()

    def mark_as_bounced(self, error_message=""):
        """Mark email as bounced"""
        self.status = self.EmailStatus.BOUNCED
        self.error_message = error_message
        self.save()


class SMSLog(models.Model):
    """Log all SMS messages sent through the system"""

    class SMSStatus(models.TextChoices):
        PENDING = "pending", _("Pending")
        SENT = "sent", _("Sent")
        DELIVERED = "delivered", _("Delivered")
        FAILED = "failed", _("Failed")
        UNDELIVERED = "undelivered", _("Undelivered")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sms_logs"
    )
    notification = models.ForeignKey(
        Notification,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sms_logs"
    )

    # SMS details
    to_phone = models.CharField(_("to phone number"), max_length=15)
    from_phone = models.CharField(
        _("from phone number"),
        max_length=15,
        blank=True,
        help_text="Sender ID or phone number"
    )
    message = models.TextField(_("message"))
    message_length = models.PositiveSmallIntegerField(
        _("message length"),
        help_text="Number of characters in the message"
    )

    # Template information
    template_type = models.CharField(
        _("template type"),
        max_length=50,
        choices=SMSTemplateType.choices,
        blank=True
    )
    template_data = models.JSONField(
        _("template data"),
        default=dict,
        blank=True
    )

    # Status and tracking
    status = models.CharField(
        _("status"),
        max_length=20,
        choices=SMSStatus.choices,
        default=SMSStatus.PENDING
    )
    message_id = models.CharField(
        _("message ID"),
        max_length=255,
        blank=True,
        help_text="SMS service provider message ID"
    )

    # Cost and delivery
    cost = models.DecimalField(
        _("cost"),
        max_digits=10,
        decimal_places=2,
        default=0,
        help_text="Cost in KES"
    )
    sent_at = models.DateTimeField(_("sent at"), null=True, blank=True)
    delivered_at = models.DateTimeField(_("delivered at"), null=True, blank=True)

    # Error handling
    error_message = models.TextField(_("error message"), blank=True)
    retry_count = models.PositiveSmallIntegerField(_("retry count"), default=0)

    # Metadata
    ip_address = models.GenericIPAddressField(
        _("IP address"), blank=True, null=True
    )
    metadata = models.JSONField(_("metadata"), default=dict, blank=True)

    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        verbose_name = _("SMS log")
        verbose_name_plural = _("SMS logs")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["to_phone", "-created_at"]),
            models.Index(fields=["status", "created_at"]),
            models.Index(fields=["message_id"]),
            models.Index(fields=["template_type"]),
        ]

    def __str__(self):
        return f"SMS to {self.to_phone}: {self.message[:30]}"

    def mark_as_sent(self, message_id=None):
        """Mark SMS as sent"""
        self.status = self.SMSStatus.SENT
        self.sent_at = timezone.now()
        if message_id:
            self.message_id = message_id
        self.save()

    def mark_as_delivered(self):
        """Mark SMS as delivered"""
        self.status = self.SMSStatus.DELIVERED
        self.delivered_at = timezone.now()
        self.save()

    def mark_as_failed(self, error_message=""):
        """Mark SMS as failed"""
        self.status = self.SMSStatus.FAILED
        self.error_message = error_message
        self.retry_count += 1
        self.save()

    def mark_as_undelivered(self, error_message=""):
        """Mark SMS as undelivered"""
        self.status = self.SMSStatus.UNDELIVERED
        self.error_message = error_message
        self.save()
