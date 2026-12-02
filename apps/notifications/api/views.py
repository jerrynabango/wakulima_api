import logging

from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework import generics, permissions, status
from rest_framework.response import Response

from apps.notifications.api.serializers import (
    MarkNotificationReadSerializer,
    NotificationSerializer,
    SendTestEmailSerializer,
    SendTestSMSSerializer,
)
from apps.notifications.models import Notification
from apps.notifications.services import (
    AfricaTalkingSMSService,
    EmailService,
    InAppNotificationService,
)

logger = logging.getLogger(__name__)


# ========== Helper function for Swagger ==========
def is_swagger_request(view):
    """Check if the request is for Swagger schema generation"""
    return getattr(view, "swagger_fake_view", False)


@extend_schema_view(
    get=extend_schema(
        tags=["Notifications"],
        description="List user's notifications",
        parameters=[
            OpenApiParameter(
                name="unread_only",
                type=str,
                location=OpenApiParameter.QUERY,
                description="Filter to show only unread notifications (true/false)",
                required=False,
            ),
        ],
        responses={200: NotificationSerializer(many=True)},
    )
)
class NotificationListView(generics.ListAPIView):
    """List user's notifications"""

    serializer_class = NotificationSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        if is_swagger_request(self):
            return Notification.objects.none()

        unread_only = (
            self.request.query_params.get("unread_only", "false").lower() == "true"
        )
        return InAppNotificationService.get_user_notifications(
            self.request.user, unread_only=unread_only
        )


@extend_schema_view(
    get=extend_schema(
        tags=["Notifications"],
        description="Get unread notification count",
        responses={200: OpenApiResponse(description="Unread count")},
    )
)
class UnreadCountView(generics.GenericAPIView):
    """Get unread notification count"""

    permission_classes = [permissions.IsAuthenticated]
    serializer_class = None

    def get(self, request):
        if is_swagger_request(self):
            return Response({"unread_count": 0})

        count = InAppNotificationService.get_unread_count(request.user)
        return Response({"unread_count": count})


@extend_schema_view(
    post=extend_schema(
        tags=["Notifications"],
        description="Mark a notification as read",
        request=MarkNotificationReadSerializer,
        responses={200: OpenApiResponse(description="Notification marked as read")},
    )
)
class MarkNotificationReadView(generics.GenericAPIView):
    """Mark a notification as read"""

    serializer_class = MarkNotificationReadSerializer
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        if is_swagger_request(self):
            return Response({"message": "Notification marked as read (mock)"})

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        result = InAppNotificationService.mark_as_read(
            serializer.validated_data["notification_id"], request.user
        )

        if result["success"]:
            return Response({"message": "Notification marked as read"})
        else:
            return Response(
                {"error": result.get("error", "Failed to mark as read")},
                status=status.HTTP_404_NOT_FOUND,
            )


@extend_schema_view(
    post=extend_schema(
        tags=["Notifications"],
        description="Mark all notifications as read",
        request=None,
        responses={
            200: OpenApiResponse(description="All notifications marked as read")
        },
    )
)
class MarkAllReadView(generics.GenericAPIView):
    """Mark all notifications as read"""

    permission_classes = [permissions.IsAuthenticated]
    serializer_class = None

    def post(self, request):
        if is_swagger_request(self):
            return Response({"message": "0 notifications marked as read (mock)"})

        result = InAppNotificationService.mark_all_as_read(request.user)
        return Response(
            {"message": f"{result.get('count', 0)} notifications marked as read"}
        )


@extend_schema_view(
    post=extend_schema(
        tags=["Notifications"],
        description="Test email service (admin only)",
        request=SendTestEmailSerializer,
        responses={200: OpenApiResponse(description="Test email sent")},
    )
)
class TestEmailView(generics.GenericAPIView):
    """Test email service (admin only)"""

    serializer_class = SendTestEmailSerializer
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        if is_swagger_request(self):
            return Response({"message": "Test email sent (mock)"})

        if not request.user.is_admin_user:
            return Response(
                {"error": "Admin access required"},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        email_service = EmailService()
        result = email_service.send_email(
            to_email=serializer.validated_data["to_email"],
            subject=serializer.validated_data["subject"],
            template_type="test",
            context={"message": serializer.validated_data["message"]},
        )

        if result["success"]:
            return Response({"message": "Test email sent"})
        else:
            return Response(
                {"error": result.get("error", "Failed to send email")},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


@extend_schema_view(
    post=extend_schema(
        tags=["Notifications"],
        description="Test SMS service (admin only)",
        request=SendTestSMSSerializer,
        responses={200: OpenApiResponse(description="Test SMS sent")},
    )
)
class TestSMSView(generics.GenericAPIView):
    """Test SMS service (admin only)"""

    serializer_class = SendTestSMSSerializer
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        if is_swagger_request(self):
            return Response({"message": "Test SMS sent (mock)"})

        if not request.user.is_admin_user:
            return Response(
                {"error": "Admin access required"},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        sms_service = AfricaTalkingSMSService()
        result = sms_service.send_sms(
            to_phone=serializer.validated_data["to_phone"],
            message=serializer.validated_data["message"],
            template_type="test",
        )

        if result["success"]:
            return Response({"message": "Test SMS sent"})
        else:
            return Response(
                {"error": result.get("error", "Failed to send SMS")},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
