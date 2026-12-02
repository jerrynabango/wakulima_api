import logging

import sentry_sdk
from drf_spectacular.utils import (
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework import generics, permissions, status, throttling
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from apps.accounts.api.serializers import (
    ChangePasswordSerializer,
    FarmerRequestStatusSerializer,
    FarmerUpgradeRequestSerializer,
    FarmerUpgradeVerifySerializer,
    ForgotPasswordSerializer,
    ProfilePictureSerializer,
    RegisterSerializer,
    RequestOTPSerializer,
    ResetPasswordWithOTPSerializer,
    UserActivityLogSerializer,
    UserProfileUpdateSerializer,
    UserSerializer,
    VerifyOTPSerializer,
)
from apps.accounts.models import User, UserActivityLog
from apps.accounts.services.auth_service import AuthService

# Monitoring imports
from monitoring.decorators import monitor_performance
from monitoring.metrics import (
    active_users,
    users_logged_in_total,
    users_registered_total,
)

logger = logging.getLogger(__name__)


def is_swagger_request(view):
    """Check if the request is for Swagger schema generation"""
    return getattr(view, "swagger_fake_view", False)


class RegisterThrottle(throttling.SimpleRateThrottle):
    """Throttle for registration endpoint"""

    scope = "register"

    def get_cache_key(self, request, view):
        if request.method == "POST" and request.data.get("email"):
            return self.cache_format % {
                "scope": self.scope,
                "ident": request.data.get("email"),
            }
        return None


class RegisterView(generics.CreateAPIView):
    """User registration endpoint"""

    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]
    throttle_classes = [RegisterThrottle]

    @extend_schema(
        tags=["Authentication"],
        operation_id="user_register",
        summary="Register a new user",
        description="Create a new user account. Role can be 'customer' or 'farmer'.",
        request=RegisterSerializer,
        responses={
            201: OpenApiResponse(
                description="User created successfully",
                response=UserSerializer,
            ),
            400: OpenApiResponse(description="Bad request"),
        },
    )
    @monitor_performance(endpoint_name="user_register")
    def post(self, request, *args, **kwargs):
        # Add Sentry context for registration
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("operation", "registration")
            if request.data.get("email"):
                scope.set_tag("user_email", request.data.get("email"))
            if request.data.get("role"):
                scope.set_tag("user_role", request.data.get("role"))

        result = AuthService.register_user(request.data)

        if result is None or not isinstance(result, dict):
            error_msg = "Registration service returned an invalid response"
            logger.error(f"❌ {error_msg}")

            with sentry_sdk.push_scope() as scope:
                scope.set_tag("error_type", "invalid_response")
                scope.set_level("error")
                sentry_sdk.capture_message(error_msg, level="error")

            return Response(
                {"error": error_msg},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        if result.get("success", False):
            user = result.get("user")

            # Track user registration metric
            role = "customer"
            if user and hasattr(user, "role"):
                role = user.role if user.role else "customer"
            users_registered_total.labels(role=role).inc()

            # Track active users (increment gauge)
            active_users.inc()

            # Log user activity
            AuthService.log_user_activity(
                user,
                UserActivityLog.ActivityType.LOGIN,
                request,
                {"action": "registration"},
            )

            # Send success to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_tag("user_id", str(user.id) if user else "unknown")
                scope.set_tag("user_role", role)
                scope.set_level("info")
                sentry_sdk.capture_message(
                    f"New user registered: {request.data.get('email', 'unknown')}",
                    level="info",
                )

            return Response(
                {
                    "user": result.get("user_data", {}),
                    "tokens": result.get("tokens", {}),
                    "message": result.get("message", "User created successfully"),
                },
                status=status.HTTP_201_CREATED,
            )
        else:
            # Send failure to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_tag("error_type", "registration_failed")
                scope.set_level("warning")
                sentry_sdk.capture_message(
                    f"Registration failed: {result.get('message', 'Unknown error')}",
                    level="warning",
                )

            return Response(
                {
                    "errors": result.get("errors", {}),
                    "message": result.get("message", "Registration failed"),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )


class CustomTokenObtainPairView(TokenObtainPairView):
    """Custom token obtain view with activity logging"""

    @extend_schema(
        tags=["Authentication"],
        operation_id="user_login",
        summary="Login to get JWT tokens",
        description="Authenticate with email and password to receive access and refresh tokens.",
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "email": {
                        "type": "string",
                        "format": "email",
                        "example": "user@example.com",
                    },
                    "password": {
                        "type": "string",
                        "format": "password",
                        "example": "password123",
                    },
                },
                "required": ["email", "password"],
            }
        },
        responses={
            200: OpenApiResponse(description="Login successful"),
            401: OpenApiResponse(description="Invalid credentials"),
        },
    )
    @monitor_performance(endpoint_name="user_login")
    def post(self, request, *args, **kwargs):
        # Add Sentry context for login attempt
        email = request.data.get("email", "unknown")
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("operation", "login")
            scope.set_tag("user_email", email)

        response = super().post(request, *args, **kwargs)

        if response.status_code == 200:
            if email:
                try:
                    user = User.objects.get(email__iexact=email)

                    # Track login metric
                    users_logged_in_total.inc()

                    # Track active users (increment gauge if not already active)
                    active_users.inc()

                    # Log login activity
                    AuthService.log_login(user, request)

                    # Send to Sentry
                    with sentry_sdk.push_scope() as scope:
                        scope.set_tag("user_id", str(user.id))
                        scope.set_tag(
                            "user_role",
                            user.role if hasattr(user, "role") else "unknown",
                        )
                        scope.set_level("info")
                        sentry_sdk.capture_message(
                            f"User logged in: {email}", level="info"
                        )

                except User.DoesNotExist:
                    pass
        else:
            # Failed login attempt
            with sentry_sdk.push_scope() as scope:
                scope.set_tag("operation", "login_failed")
                scope.set_tag("user_email", email)
                scope.set_level("warning")
                sentry_sdk.capture_message(
                    f"Failed login attempt for: {email}", level="warning"
                )

        return response


class CustomTokenRefreshView(TokenRefreshView):
    """Custom token refresh view with Swagger tags"""

    @extend_schema(
        tags=["Authentication"],
        operation_id="token_refresh",
        summary="Refresh access token",
        description="Use refresh token to get a new access token.",
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "refresh": {
                        "type": "string",
                        "description": "Refresh token",
                        "example": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                    },
                },
                "required": ["refresh"],
            }
        },
        responses={
            200: OpenApiResponse(
                description="Token refreshed successfully",
                response={
                    "type": "object",
                    "properties": {
                        "access": {
                            "type": "string",
                            "description": "New access token",
                        }
                    },
                },
            ),
            401: OpenApiResponse(description="Invalid or expired refresh token"),
        },
    )
    @monitor_performance(endpoint_name="token_refresh")
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)


class LogoutView(APIView):
    """Logout user by blacklisting refresh token"""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        tags=["Authentication"],
        operation_id="user_logout",
        summary="Logout user",
        description="Invalidate refresh token to logout.",
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "refresh": {
                        "type": "string",
                        "description": "Refresh token",
                    },
                },
                "required": ["refresh"],
            }
        },
        responses={
            205: OpenApiResponse(description="Logout successful"),
            400: OpenApiResponse(description="Bad request"),
        },
    )
    @monitor_performance(endpoint_name="user_logout")
    def post(self, request):
        refresh_token = request.data.get("refresh")

        # Add Sentry context
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("operation", "logout")
            scope.set_tag("user_id", str(request.user.id))
            scope.set_tag("user_email", request.user.email)

        if not refresh_token:
            return Response(
                {"error": "Refresh token is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        result = AuthService.blacklist_token(refresh_token)

        if result.get("success", False):
            # Decrement active users gauge
            active_users.dec()

            AuthService.log_logout(request.user, request)

            # Send to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_level("info")
                sentry_sdk.capture_message(
                    f"User logged out: {request.user.email}", level="info"
                )

            return Response(
                {"message": "Successfully logged out"},
                status=status.HTTP_205_RESET_CONTENT,
            )
        else:
            error_msg = result.get("error", "Logout failed")

            with sentry_sdk.push_scope() as scope:
                scope.set_tag("error_type", "logout_failed")
                scope.set_level("warning")
                sentry_sdk.capture_message(
                    f"Logout failed for {request.user.email}: {error_msg}",
                    level="warning",
                )

            return Response(
                {"error": error_msg},
                status=status.HTTP_400_BAD_REQUEST,
            )


class ProfileView(APIView):
    """View user profile"""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        tags=["Profile"],
        operation_id="user_profile_get",
        summary="Get user profile",
        description="Retrieve the authenticated user's profile information.",
        responses={200: UserSerializer()},
    )
    @monitor_performance(endpoint_name="user_profile_get")
    def get(self, request):
        # Add Sentry context
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("operation", "get_profile")
            scope.set_tag("user_id", str(request.user.id))

        result = AuthService.get_user_profile(request.user)

        if result is None or not isinstance(result, dict):
            error_msg = "Failed to get profile"
            logger.error(f"❌ {error_msg} for user {request.user.id}")

            with sentry_sdk.push_scope() as scope:
                scope.set_tag("error_type", "profile_get_failed")
                scope.set_level("error")
                sentry_sdk.capture_message(error_msg, level="error")

            return Response(
                {"error": error_msg},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response(result, status=status.HTTP_200_OK)


class ProfileUpdateView(APIView):
    """Update user profile information"""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        tags=["Profile"],
        operation_id="user_profile_update",
        summary="Update user profile",
        description="Update full name and phone number.",
        request=UserProfileUpdateSerializer,
        responses={
            200: UserSerializer(),
            400: OpenApiResponse(description="Bad request"),
        },
    )
    @monitor_performance(endpoint_name="user_profile_update")
    def put(self, request):
        # Add Sentry context
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("operation", "update_profile")
            scope.set_tag("user_id", str(request.user.id))
            scope.set_tag("user_email", request.user.email)
            if request.data.get("full_name"):
                scope.set_tag("full_name_updated", "true")

        serializer = UserProfileUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)

        result = AuthService.update_user_profile(
            request.user, serializer.validated_data
        )

        if result is None or not isinstance(result, dict):
            error_msg = "Profile update service returned invalid response"
            logger.error(f"❌ {error_msg} for user {request.user.id}")

            with sentry_sdk.push_scope() as scope:
                scope.set_tag("error_type", "profile_update_failed")
                scope.set_level("error")
                sentry_sdk.capture_message(error_msg, level="error")

            return Response(
                {"error": error_msg},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        if result.get("success", False):
            AuthService.log_user_activity(
                request.user,
                UserActivityLog.ActivityType.PROFILE_UPDATE,
                request,
                {"updated_fields": result.get("updated_fields", [])},
            )

            # Send to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_level("info")
                sentry_sdk.capture_message(
                    f"Profile updated for user: {request.user.email}", level="info"
                )

            return Response(result.get("user_data", {}), status=status.HTTP_200_OK)

        return Response(
            {"error": result.get("message", "Profile update failed")},
            status=status.HTTP_400_BAD_REQUEST,
        )


class ProfilePictureUploadView(APIView):
    """Upload or update profile picture"""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        tags=["Profile"],
        operation_id="profile_picture_upload",
        summary="Upload profile picture",
        description="Upload a profile picture image file.",
        request=ProfilePictureSerializer,
        responses={
            200: UserSerializer(),
            400: OpenApiResponse(description="Bad request"),
        },
    )
    @monitor_performance(endpoint_name="profile_picture_upload")
    def post(self, request):
        # Add Sentry context
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("operation", "profile_picture_upload")
            scope.set_tag("user_id", str(request.user.id))
            scope.set_tag("user_email", request.user.email)
            if request.FILES.get("profile_picture"):
                scope.set_tag("file_size", str(request.FILES["profile_picture"].size))

        serializer = ProfilePictureSerializer(
            instance=request.user, data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)

        result = AuthService.upload_profile_picture(
            request.user, serializer.validated_data.get("profile_picture")
        )

        if result is None or not isinstance(result, dict):
            error_msg = "Upload service returned invalid response"
            logger.error(f"❌ {error_msg} for user {request.user.id}")

            with sentry_sdk.push_scope() as scope:
                scope.set_tag("error_type", "profile_picture_upload_failed")
                scope.set_level("error")
                sentry_sdk.capture_message(error_msg, level="error")

            return Response(
                {"error": error_msg},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        if result.get("success", False):
            AuthService.log_user_activity(
                request.user,
                UserActivityLog.ActivityType.PROFILE_PICTURE_UPLOAD,
                request,
                {"profile_picture": result.get("user_data", {}).get("profile_picture")},
            )

            # Send to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_level("info")
                sentry_sdk.capture_message(
                    f"Profile picture uploaded for user: {request.user.email}",
                    level="info",
                )

            return Response(result.get("user_data", {}), status=status.HTTP_200_OK)
        else:
            return Response(
                {"error": result.get("message", "Upload failed")},
                status=status.HTTP_400_BAD_REQUEST,
            )


class ProfilePictureDeleteView(APIView):
    """Delete profile picture"""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        tags=["Profile"],
        operation_id="profile_picture_delete",
        summary="Delete profile picture",
        description="Remove the user's profile picture.",
        responses={
            200: OpenApiResponse(description="Profile picture deleted"),
            400: OpenApiResponse(description="No profile picture to delete"),
        },
    )
    @monitor_performance(endpoint_name="profile_picture_delete")
    def delete(self, request):
        # Add Sentry context
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("operation", "profile_picture_delete")
            scope.set_tag("user_id", str(request.user.id))
            scope.set_tag("user_email", request.user.email)

        result = AuthService.delete_profile_picture(request.user)

        if result is None or not isinstance(result, dict):
            error_msg = "Delete service returned invalid response"
            logger.error(f"❌ {error_msg} for user {request.user.id}")

            with sentry_sdk.push_scope() as scope:
                scope.set_tag("error_type", "profile_picture_delete_failed")
                scope.set_level("error")
                sentry_sdk.capture_message(error_msg, level="error")

            return Response(
                {"error": error_msg},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        if result.get("success", False):
            AuthService.log_user_activity(
                request.user,
                UserActivityLog.ActivityType.PROFILE_PICTURE_DELETE,
                request,
                {"action": "deleted_profile_picture"},
            )

            # Send to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_level("info")
                sentry_sdk.capture_message(
                    f"Profile picture deleted for user: {request.user.email}",
                    level="info",
                )

            return Response(
                {"message": result.get("message", "Profile picture deleted")},
                status=status.HTTP_200_OK,
            )
        else:
            return Response(
                {"error": result.get("message", "Delete failed")},
                status=status.HTTP_400_BAD_REQUEST,
            )


class ChangePasswordView(APIView):
    """Change user password"""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        tags=["Authentication"],
        operation_id="user_change_password",
        summary="Change password",
        description="Change authenticated user's password.",
        request=ChangePasswordSerializer,
        responses={
            200: OpenApiResponse(description="Password changed successfully"),
            400: OpenApiResponse(description="Bad request"),
        },
    )
    @monitor_performance(endpoint_name="user_change_password")
    def post(self, request):
        # Add Sentry context
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("operation", "change_password")
            scope.set_tag("user_id", str(request.user.id))
            scope.set_tag("user_email", request.user.email)

        serializer = ChangePasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # Extract validated data with proper defaults
        old_password = serializer.validated_data.get("old_password", "")
        new_password = serializer.validated_data.get("new_password", "")
        confirm_password = serializer.validated_data.get("confirm_new_password", "")

        result = AuthService.change_password(
            user=request.user,
            old_password=old_password,
            new_password=new_password,
            confirm_password=confirm_password,
        )

        if result is None or not isinstance(result, dict):
            error_msg = "Password change service returned invalid response"
            logger.error(f"❌ {error_msg} for user {request.user.id}")

            with sentry_sdk.push_scope() as scope:
                scope.set_tag("error_type", "password_change_failed")
                scope.set_level("error")
                sentry_sdk.capture_message(error_msg, level="error")

            return Response(
                {"error": error_msg},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        if result.get("success", False):
            AuthService.log_user_activity(
                request.user,
                UserActivityLog.ActivityType.PASSWORD_CHANGE,
                request,
                {"action": "password_changed"},
            )

            # Send to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_level("info")
                sentry_sdk.capture_message(
                    f"Password changed for user: {request.user.email}", level="info"
                )

            return Response(
                {"message": result.get("message", "Password changed")},
                status=status.HTTP_200_OK,
            )
        else:
            return Response(
                {
                    "error": result.get("message", "Password change failed"),
                    "details": result.get("errors", {}),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )


class ForgotPasswordView(APIView):
    """Request password reset (sends OTP)"""

    permission_classes = [permissions.AllowAny]
    throttle_classes = [throttling.AnonRateThrottle]

    @extend_schema(
        tags=["Authentication"],
        operation_id="user_forgot_password",
        summary="Request password reset OTP",
        description="Send OTP to registered email for password reset.",
        request=ForgotPasswordSerializer,
        responses={
            200: OpenApiResponse(description="OTP sent"),
            400: OpenApiResponse(description="Bad request"),
        },
    )
    @monitor_performance(endpoint_name="user_forgot_password")
    def post(self, request):
        # Add Sentry context
        email = request.data.get("email", "unknown")
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("operation", "forgot_password")
            scope.set_tag("user_email", email)

        serializer = ForgotPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        email = serializer.validated_data.get("email", "")

        result = AuthService.request_password_reset(email=email, request=request)

        if result is None or not isinstance(result, dict):
            error_msg = "Service returned invalid response"
            logger.error(f"❌ {error_msg} for email {email}")

            with sentry_sdk.push_scope() as scope:
                scope.set_tag("error_type", "password_reset_request_failed")
                scope.set_level("error")
                sentry_sdk.capture_message(error_msg, level="error")

            return Response(
                {"error": error_msg},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        if result.get("success", False):
            # Send to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_level("info")
                sentry_sdk.capture_message(
                    f"Password reset OTP sent to: {email}", level="info"
                )

            return Response(
                {"message": result.get("message", "OTP sent")},
                status=status.HTTP_200_OK,
            )
        else:
            return Response(
                {"error": result.get("message", "Failed to send OTP")},
                status=status.HTTP_400_BAD_REQUEST,
            )


class RequestOTPView(APIView):
    """Request OTP for password reset or email verification"""

    permission_classes = [permissions.AllowAny]
    throttle_classes = [throttling.AnonRateThrottle]

    @extend_schema(
        tags=["Authentication"],
        operation_id="user_request_otp",
        summary="Request OTP",
        description="Request OTP for password reset or email verification.",
        request=RequestOTPSerializer,
        responses={
            200: OpenApiResponse(description="OTP sent"),
            400: OpenApiResponse(description="Bad request"),
        },
    )
    @monitor_performance(endpoint_name="user_request_otp")
    def post(self, request):
        # Add Sentry context
        email = request.data.get("email", "unknown")
        purpose = request.data.get("purpose", "unknown")
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("operation", "request_otp")
            scope.set_tag("user_email", email)
            scope.set_tag("otp_purpose", purpose)

        serializer = RequestOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        email = serializer.validated_data.get("email", "")
        purpose = serializer.validated_data.get("purpose", "")

        try:
            user = User.objects.get(email__iexact=email)
            if not user.is_active:
                return Response(
                    {"error": "This account is inactive"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if purpose == "password_reset":
                result = AuthService.send_otp(user, "password_reset", send_via="email")
            elif purpose == "email_verification":
                if user.is_email_verified:
                    return Response(
                        {"error": "Email already verified"},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                result = AuthService.send_otp(
                    user, "email_verification", send_via="email"
                )
            else:
                result = {"success": False, "message": "Invalid purpose"}

            if result is None or not isinstance(result, dict):
                error_msg = "Service returned invalid response"
                logger.error(f"❌ {error_msg} for email {email}")

                with sentry_sdk.push_scope() as scope:
                    scope.set_tag("error_type", "otp_request_failed")
                    scope.set_level("error")
                    sentry_sdk.capture_message(error_msg, level="error")

                return Response(
                    {"error": error_msg},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR,
                )

            if result.get("success", False):
                # Send to Sentry
                with sentry_sdk.push_scope() as scope:
                    scope.set_level("info")
                    sentry_sdk.capture_message(
                        f"OTP sent to {email} for {purpose}", level="info"
                    )

                return Response(
                    {"message": result.get("message", "OTP sent")},
                    status=status.HTTP_200_OK,
                )
            else:
                return Response(
                    {"error": result.get("message", "Failed to send OTP")},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        except User.DoesNotExist:
            # Don't reveal if email exists or not for security
            return Response(
                {"message": "If the email exists in our system, an OTP has been sent."},
                status=status.HTTP_200_OK,
            )


class VerifyOTPView(APIView):
    """Verify OTP for email verification or password reset"""

    permission_classes = [permissions.AllowAny]

    @extend_schema(
        tags=["Authentication"],
        operation_id="user_verify_otp",
        summary="Verify OTP",
        description="Verify OTP for email verification or password reset.",
        request=VerifyOTPSerializer,
        responses={
            200: OpenApiResponse(description="OTP verified"),
            400: OpenApiResponse(description="Invalid OTP"),
        },
    )
    @monitor_performance(endpoint_name="user_verify_otp")
    def post(self, request):
        # Add Sentry context
        email = request.data.get("email", "unknown")
        purpose = request.data.get("purpose", "unknown")
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("operation", "verify_otp")
            scope.set_tag("user_email", email)
            scope.set_tag("otp_purpose", purpose)

        serializer = VerifyOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        email = serializer.validated_data.get("email", "")
        otp = serializer.validated_data.get("otp", "")
        purpose = serializer.validated_data.get("purpose", "")

        try:
            user = User.objects.get(email__iexact=email)

            if purpose == "email_verification":
                result = AuthService.verify_email_with_otp(user, otp, request)
            else:
                result = AuthService.verify_otp(user, otp, purpose)

            if result is None or not isinstance(result, dict):
                error_msg = "Verification service returned invalid response"
                logger.error(f"❌ {error_msg} for email {email}")

                with sentry_sdk.push_scope() as scope:
                    scope.set_tag("error_type", "otp_verification_failed")
                    scope.set_level("error")
                    sentry_sdk.capture_message(error_msg, level="error")

                return Response(
                    {"error": error_msg},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR,
                )

            if result.get("success", False):
                # Send to Sentry
                with sentry_sdk.push_scope() as scope:
                    scope.set_level("info")
                    sentry_sdk.capture_message(
                        f"OTP verified for {email} for {purpose}", level="info"
                    )

                return Response(
                    {"message": result.get("message", "OTP verified")},
                    status=status.HTTP_200_OK,
                )
            else:
                return Response(
                    {"error": result.get("message", "Invalid OTP")},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        except User.DoesNotExist:
            return Response(
                {"error": "User not found"}, status=status.HTTP_404_NOT_FOUND
            )


class ResetPasswordWithOTPView(APIView):
    """Reset password using OTP"""

    permission_classes = [permissions.AllowAny]

    @extend_schema(
        tags=["Authentication"],
        operation_id="user_reset_password_otp",
        summary="Reset password with OTP",
        description="Reset password using OTP received via email.",
        request=ResetPasswordWithOTPSerializer,
        responses={
            200: OpenApiResponse(description="Password reset successful"),
            400: OpenApiResponse(description="Bad request"),
        },
    )
    @monitor_performance(endpoint_name="user_reset_password_otp")
    def post(self, request):
        # Add Sentry context
        email = request.data.get("email", "unknown")
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("operation", "reset_password_with_otp")
            scope.set_tag("user_email", email)

        serializer = ResetPasswordWithOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        email = serializer.validated_data.get("email", "")
        otp = serializer.validated_data.get("otp", "")
        new_password = serializer.validated_data.get("new_password", "")
        confirm_password = serializer.validated_data.get("confirm_new_password", "")

        result = AuthService.reset_password_with_otp(
            email=email,
            otp=otp,
            new_password=new_password,
            confirm_password=confirm_password,
            request=request,
        )

        if result is None or not isinstance(result, dict):
            error_msg = "Password reset service returned invalid response"
            logger.error(f"❌ {error_msg} for email {email}")

            with sentry_sdk.push_scope() as scope:
                scope.set_tag("error_type", "password_reset_failed")
                scope.set_level("error")
                sentry_sdk.capture_message(error_msg, level="error")

            return Response(
                {"error": error_msg},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        if result.get("success", False):
            # Send to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_level("info")
                sentry_sdk.capture_message(
                    f"Password reset successful for: {email}", level="info"
                )

            return Response(
                {"message": result.get("message", "Password reset successful")},
                status=status.HTTP_200_OK,
            )
        else:
            return Response(
                {
                    "error": result.get("message", "Password reset failed"),
                    "details": result.get("errors", {}),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )


@extend_schema_view(
    post=extend_schema(
        tags=["Authentication"],
        operation_id="user_resend_verification_otp",
        summary="Resend verification OTP",
        description="Resend email verification OTP to user's email.",
        request=None,
        responses={
            200: OpenApiResponse(description="OTP sent"),
            400: OpenApiResponse(description="Email already verified"),
        },
    )
)
class ResendVerificationOTPView(generics.GenericAPIView):
    """Resend email verification OTP"""

    permission_classes = [permissions.IsAuthenticated]
    serializer_class = None  # No serializer needed for this endpoint

    @monitor_performance(endpoint_name="user_resend_verification_otp")
    def post(self, request):
        # Add Sentry context
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("operation", "resend_verification_otp")
            scope.set_tag("user_id", str(request.user.id))
            scope.set_tag("user_email", request.user.email)

        if request.user.is_email_verified:
            return Response(
                {"error": "Email already verified"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        result = AuthService.send_verification_otp(request.user, request)

        if result is None or not isinstance(result, dict):
            error_msg = "Service returned invalid response"
            logger.error(f"❌ {error_msg} for user {request.user.id}")

            with sentry_sdk.push_scope() as scope:
                scope.set_tag("error_type", "resend_otp_failed")
                scope.set_level("error")
                sentry_sdk.capture_message(error_msg, level="error")

            return Response(
                {"error": error_msg},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        if result.get("success", False):
            # Send to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_level("info")
                sentry_sdk.capture_message(
                    f"Verification OTP resent to: {request.user.email}", level="info"
                )

            return Response(
                {"message": result.get("message", "OTP sent")},
                status=status.HTTP_200_OK,
            )
        else:
            return Response(
                {"error": result.get("message", "Failed to send OTP")},
                status=status.HTTP_400_BAD_REQUEST,
            )


class RequestFarmerUpgradeView(APIView):
    """Request farmer upgrade (sends OTP)"""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        tags=["Farmer"],
        operation_id="farmer_upgrade_request",
        summary="Request farmer upgrade",
        description="Request to upgrade customer account to farmer. OTP will be sent to email.",
        request=FarmerUpgradeRequestSerializer,
        responses={
            200: OpenApiResponse(description="OTP sent"),
            400: OpenApiResponse(description="Bad request"),
        },
    )
    @monitor_performance(endpoint_name="farmer_upgrade_request")
    def post(self, request):
        # Add Sentry context
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("operation", "farmer_upgrade_request")
            scope.set_tag("user_id", str(request.user.id))
            scope.set_tag("user_email", request.user.email)
            scope.set_tag(
                "current_role",
                request.user.role if hasattr(request.user, "role") else "unknown",
            )

        result = AuthService.request_farmer_upgrade(request.user, request)

        if result is None or not isinstance(result, dict):
            error_msg = "Service returned invalid response"
            logger.error(f"❌ {error_msg} for user {request.user.id}")

            with sentry_sdk.push_scope() as scope:  # ← fixed
                scope.set_tag("error_type", "farmer_upgrade_request_failed")
                scope.set_level("error")
                sentry_sdk.capture_message(error_msg, level="error")

            return Response(
                {"error": error_msg},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        if result.get("success", False):
            # Send to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_level("info")
                sentry_sdk.capture_message(
                    f"Farmer upgrade requested for: {request.user.email}", level="info"
                )

            return Response(
                {"message": result.get("message", "OTP sent")},
                status=status.HTTP_200_OK,
            )
        else:
            return Response(
                {"error": result.get("message", "Failed to request farmer upgrade")},
                status=status.HTTP_400_BAD_REQUEST,
            )


class VerifyFarmerUpgradeView(APIView):
    """Verify OTP and upgrade to farmer"""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        tags=["Farmer"],
        operation_id="farmer_upgrade_verify",
        summary="Verify farmer upgrade",
        description="Verify OTP to complete farmer upgrade.",
        request=FarmerUpgradeVerifySerializer,
        responses={
            200: OpenApiResponse(description="Farmer upgrade successful"),
            400: OpenApiResponse(description="Bad request"),
        },
    )
    @monitor_performance(endpoint_name="farmer_upgrade_verify")
    def post(self, request):
        # Add Sentry context
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("operation", "farmer_upgrade_verify")
            scope.set_tag("user_id", str(request.user.id))
            scope.set_tag("user_email", request.user.email)
            scope.set_tag(
                "current_role",
                request.user.role if hasattr(request.user, "role") else "unknown",
            )

        serializer = FarmerUpgradeVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        otp = serializer.validated_data.get("otp", "")

        result = AuthService.verify_farmer_upgrade(
            user=request.user,
            otp=otp,
            request=request,
        )

        if result is None or not isinstance(result, dict):
            error_msg = "Verification service returned invalid response"
            logger.error(f"❌ {error_msg} for user {request.user.id}")

            with sentry_sdk.push_scope() as scope:
                scope.set_tag("error_type", "farmer_upgrade_verify_failed")
                scope.set_level("error")
                sentry_sdk.capture_message(error_msg, level="error")

            return Response(
                {"error": error_msg},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        if result.get("success", False):
            # Track user role change in metrics
            users_registered_total.labels(role="farmer").inc()

            # Send to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_level("info")
                sentry_sdk.capture_message(
                    f"User upgraded to farmer: {request.user.email}", level="info"
                )

            return Response(
                {
                    "message": result.get("message", "Farmer upgrade successful"),
                    "user": result.get("user_data", {}),
                    "role": result.get("user_data", {}).get("role"),
                },
                status=status.HTTP_200_OK,
            )
        else:
            return Response(
                {"error": result.get("message", "Farmer upgrade failed")},
                status=status.HTTP_400_BAD_REQUEST,
            )


class FarmerRequestStatusView(APIView):
    """Get farmer upgrade request status"""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        tags=["Farmer"],
        operation_id="farmer_upgrade_status",
        summary="Get farmer upgrade status",
        description="Check current farmer upgrade request status.",
        responses={200: FarmerRequestStatusSerializer()},
    )
    @monitor_performance(endpoint_name="farmer_upgrade_status")
    def get(self, request):
        # Add Sentry context
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("operation", "farmer_upgrade_status")
            scope.set_tag("user_id", str(request.user.id))

        result = AuthService.get_farmer_request_status(request.user)

        if result is None or not isinstance(result, dict):
            return Response(
                {"has_requested": False, "status": None, "requested_at": None},
                status=status.HTTP_200_OK,
            )

        return Response(result, status=status.HTTP_200_OK)


class UserActivityLogView(generics.ListAPIView):
    """View user activity logs"""

    serializer_class = UserActivityLogSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        """Get user activity logs with proper queryset handling"""
        if is_swagger_request(self):
            return UserActivityLog.objects.none()

        try:
            queryset = AuthService.get_user_activity_logs(self.request.user, limit=100)
        except Exception as e:
            logger.error(
                f"❌ Error fetching activity logs for user {self.request.user.id}: {e}"
            )

            # Send to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_tag("operation", "get_activity_logs")
                scope.set_tag("user_id", str(self.request.user.id))
                scope.set_tag("error_type", "activity_logs_fetch_failed")
                scope.set_level("warning")
                sentry_sdk.capture_exception(e)

            queryset = UserActivityLog.objects.none()

        if queryset is None:
            return UserActivityLog.objects.none()

        return queryset

    @extend_schema(
        tags=["Activity"],
        operation_id="user_activity_logs",
        summary="Get user activity logs",
        description="Retrieve last 100 user activity logs.",
        responses={200: UserActivityLogSerializer(many=True)},
    )
    @monitor_performance(endpoint_name="user_activity_logs")
    def get(self, request, *args, **kwargs):
        # Add Sentry context
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("operation", "get_activity_logs")
            scope.set_tag("user_id", str(request.user.id))

        return super().get(request, *args, **kwargs)
