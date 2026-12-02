import json
import logging
import sentry_sdk

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    OpenApiTypes,
    extend_schema,
)
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.orders.models import Order
from apps.orders.permissions import IsOrderOwnerOrAdmin
from apps.payments.api.serializers import (
    CapturePayPalPaymentSerializer,
    InitiateMpesaPaymentSerializer,
    InitiatePayPalPaymentSerializer,
    PaymentSerializer,
    RefundSerializer,
)
from apps.payments.models import Payment
from apps.payments.services import (
    MpesaPaymentService,
    PaymentService,
    PayPalPaymentService,
    RefundService,
)
from apps.payments.webhook_handlers import (
    MpesaWebhookHandler,
    PayPalWebhookHandler,
)

# Monitoring imports
from monitoring.decorators import (
    monitor_performance,
    circuit_breaker,
    track_mpesa_payment,
    track_paypal_payment
)
from monitoring.metrics import (
    mpesa_payment_total,
    paypal_payment_total,
    mpesa_callback_total,
    payment_amount_total
)

logger = logging.getLogger(__name__)


def get_client_ip(request):
    """Helper function to get client IP"""
    x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if x_forwarded_for:
        return x_forwarded_for.split(",")[0]
    return request.META.get("REMOTE_ADDR")


class InitiateMpesaPaymentView(APIView):
    """Initiate M-Pesa STK Push payment"""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        tags=["Payments"],
        description="Initiate M-Pesa payment for an order",
        request=InitiateMpesaPaymentSerializer,
        responses={200: PaymentSerializer()},
    )
    @monitor_performance(endpoint_name='initiate_mpesa_payment')
    @circuit_breaker(service_name='mpesa')
    @track_mpesa_payment(status='initiated')
    def post(self, request, order_id):
        order = get_object_or_404(Order, id=order_id, user=request.user)

        serializer = InitiateMpesaPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        phone_number = serializer.validated_data["phone_number"]

        # Add Sentry context for payment tracking
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("payment_gateway", "mpesa")
            scope.set_tag("operation", "initiate_payment")
            scope.set_tag("order_id", str(order.id))
            scope.set_tag("user_id", str(request.user.id))
            scope.set_tag("phone_number", phone_number[-4:])  # Last 4 digits only for privacy

        # Track payment amount
        payment_amount_total.labels(gateway='mpesa').inc(order.total_amount)

        result = MpesaPaymentService.initiate_payment(
            order=order,
            user=request.user,
            phone_number=phone_number,
        )

        if result["success"]:
            # Track successful initiation
            mpesa_payment_total.labels(status='initiated').inc()

            # Send success to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_tag("payment_status", "initiated")
                scope.set_level("info")
                sentry_sdk.capture_message(
                    f"M-Pesa payment initiated for order {order.id}",
                    level="info"
                )

            return Response(
                {
                    "message": result["message"],
                    "payment": PaymentSerializer(result["payment"]).data,
                    "checkout_request_id": result.get("checkout_request_id"),
                },
                status=status.HTTP_200_OK,
            )
        else:
            # Track failure
            mpesa_payment_total.labels(status='failed').inc()

            # Send failure to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_tag("payment_status", "failed")
                scope.set_tag("error_message", result["message"])
                scope.set_level("error")
                sentry_sdk.capture_message(
                    f"M-Pesa payment failed for order {order.id}: {result['message']}",
                    level="error"
                )

            return Response(
                {"error": result["message"]},
                status=status.HTTP_400_BAD_REQUEST,
            )


class MpesaCallbackView(APIView):
    """M-Pesa webhook callback endpoint using webhook handler"""

    permission_classes = [permissions.AllowAny]
    parser_classes = []

    @extend_schema(
        tags=["Payments"],
        description="M-Pesa callback endpoint (webhook)",
        request={
            "application/json": {
                "type": "object",
                "description": "M-Pesa callback payload",
            }
        },
        responses={200: None},
    )
    @monitor_performance(endpoint_name='mpesa_callback')
    def post(self, request):
        client_ip = get_client_ip(request)
        logger.info(f"M-Pesa callback received from IP: {client_ip}")

        # Add Sentry context
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("payment_gateway", "mpesa")
            scope.set_tag("operation", "callback")
            scope.set_tag("client_ip", client_ip)

        # Get raw body and parse JSON
        raw_body = request.body
        try:
            data = json.loads(raw_body.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            logger.error(f"Failed to parse M-Pesa callback JSON: {str(e)}")
            mpesa_callback_total.labels(result_code='invalid_json').inc()

            # Send to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_tag("error_type", "invalid_json")
                scope.set_level("error")
                sentry_sdk.capture_exception(e)

            return Response(
                {"ResultCode": 1, "ResultDesc": "Invalid JSON"},
                status=status.HTTP_200_OK,
            )

        handler = MpesaWebhookHandler()

        if not handler.validate_signature(
            request_data=data, client_ip=client_ip, raw_body=raw_body
        ):
            logger.error(
                f"M-Pesa webhook validation failed for IP: {client_ip}"
            )
            mpesa_callback_total.labels(result_code='invalid_signature').inc()

            # Send to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_tag("error_type", "invalid_signature")
                scope.set_level("warning")
                sentry_sdk.capture_message(
                    f"M-Pesa callback invalid signature from {client_ip}",
                    level="warning"
                )

            return Response(
                {"ResultCode": 1, "ResultDesc": "Invalid signature"},
                status=status.HTTP_200_OK,
            )

        result = handler.process_event(data)

        # Track callback result
        result_code = result.get('result_code', 0)
        mpesa_callback_total.labels(result_code=str(result_code)).inc()

        # Add result to Sentry context
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("result_code", str(result_code))
            scope.set_tag("payment_status", "success" if result_code == 0 else "failed")

        if result.get("success"):
            # Track successful payment
            if result_code == 0:
                mpesa_payment_total.labels(status='success').inc()
                payment_amount_total.labels(gateway='mpesa').inc(
                    result.get('amount', 0)
                )

                # Send success to Sentry
                with sentry_sdk.push_scope() as scope:
                    scope.set_tag("payment_status", "success")
                    scope.set_level("info")
                    sentry_sdk.capture_message(
                        f"M-Pesa payment successful: {result.get('amount', 0)}",
                        level="info"
                    )
            else:
                # Send failure to Sentry
                with sentry_sdk.push_scope() as scope:
                    scope.set_tag("payment_status", "failed")
                    scope.set_tag("result_desc", result.get("result_desc", ""))
                    scope.set_level("error")
                    sentry_sdk.capture_message(
                        f"M-Pesa payment failed: {result.get('result_desc', 'Unknown error')}",
                        level="error"
                    )

            return Response(
                {
                    "ResultCode": 0,
                    "ResultDesc": result.get("result_desc", "Success"),
                }
            )
        else:
            mpesa_payment_total.labels(status='failed').inc()
            return Response(
                {
                    "ResultCode": result.get("result_code", 1),
                    "ResultDesc": result.get("result_desc", "Failed"),
                },
                status=status.HTTP_200_OK,
            )


class QueryMpesaPaymentView(APIView):
    """Query M-Pesa payment status"""

    permission_classes = [permissions.IsAuthenticated, IsOrderOwnerOrAdmin]

    @extend_schema(
        tags=["Payments"],
        description="Query M-Pesa payment status",
        responses={200: PaymentSerializer()},
    )
    @monitor_performance(endpoint_name='query_mpesa_payment')
    def get(self, request, payment_id):
        payment = PaymentService.get_payment(payment_id, request.user)
        result = MpesaPaymentService.query_payment_status(payment)

        # Add Sentry context
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("payment_gateway", "mpesa")
            scope.set_tag("operation", "query")
            scope.set_tag("payment_id", str(payment.id))
            scope.set_tag("payment_status", payment.status)

        return Response(
            {
                "payment": PaymentSerializer(payment).data,
                "query_result": result,
            }
        )


class InitiatePayPalPaymentView(APIView):
    """Initiate PayPal payment"""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        tags=["Payments"],
        description="Initiate PayPal payment for an order",
        request=InitiatePayPalPaymentSerializer,
        responses={200: None},
    )
    @monitor_performance(endpoint_name='initiate_paypal_payment')
    @circuit_breaker(service_name='paypal')
    @track_paypal_payment(status='initiated')
    def post(self, request, order_id):
        order = get_object_or_404(Order, id=order_id, user=request.user)

        # Add Sentry context
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("payment_gateway", "paypal")
            scope.set_tag("operation", "initiate_payment")
            scope.set_tag("order_id", str(order.id))
            scope.set_tag("user_id", str(request.user.id))

        serializer = InitiatePayPalPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # Track payment amount
        payment_amount_total.labels(gateway='paypal').inc(order.total_amount)

        result = PayPalPaymentService.initiate_payment(
            order=order,
            user=request.user,
            return_url=serializer.validated_data["return_url"],
            cancel_url=serializer.validated_data["cancel_url"],
        )

        if result["success"]:
            # Track successful initiation
            paypal_payment_total.labels(status='initiated').inc()

            # Send to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_tag("payment_status", "initiated")
                scope.set_level("info")
                sentry_sdk.capture_message(
                    f"PayPal payment initiated for order {order.id}",
                    level="info"
                )

            return Response(
                {
                    "approval_url": result["approval_url"],
                    "order_id": result["order_id"],
                    "payment_id": result["payment"].id,
                },
                status=status.HTTP_200_OK,
            )
        else:
            # Track failure
            paypal_payment_total.labels(status='failed').inc()

            # Send failure to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_tag("payment_status", "failed")
                scope.set_tag("error_message", result["message"])
                scope.set_level("error")
                sentry_sdk.capture_message(
                    f"PayPal payment failed for order {order.id}: {result['message']}",
                    level="error"
                )

            return Response(
                {"error": result["message"]},
                status=status.HTTP_400_BAD_REQUEST,
            )


class CapturePayPalPaymentView(APIView):
    """Capture PayPal payment after approval"""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        tags=["Payments"],
        description="Capture PayPal payment after user approval",
        request=CapturePayPalPaymentSerializer,
        responses={200: PaymentSerializer()},
    )
    @monitor_performance(endpoint_name='capture_paypal_payment')
    @circuit_breaker(service_name='paypal')
    def post(self, request, payment_id):
        payment = PaymentService.get_payment(payment_id, request.user)

        # Add Sentry context
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("payment_gateway", "paypal")
            scope.set_tag("operation", "capture")
            scope.set_tag("payment_id", str(payment.id))
            scope.set_tag("user_id", str(request.user.id))

        serializer = CapturePayPalPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        result = PayPalPaymentService.capture_payment(
            payment=payment, payer_id=serializer.validated_data["payer_id"]
        )

        if result["success"]:
            # Track successful capture
            paypal_payment_total.labels(status='success').inc()
            payment_amount_total.labels(gateway='paypal').inc(
                result.get('amount', 0)
            )

            # Send to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_tag("payment_status", "success")
                scope.set_level("info")
                sentry_sdk.capture_message(
                    f"PayPal payment captured: {result.get('amount', 0)}",
                    level="info"
                )

            return Response(
                {
                    "message": result["message"],
                    "payment": PaymentSerializer(payment).data,
                    "capture_id": result["capture_id"],
                },
                status=status.HTTP_200_OK,
            )
        else:
            # Track failure
            paypal_payment_total.labels(status='failed').inc()

            # Send failure to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_tag("payment_status", "failed")
                scope.set_tag("error_message", result["message"])
                scope.set_level("error")
                sentry_sdk.capture_message(
                    f"PayPal capture failed: {result['message']}",
                    level="error"
                )

            return Response(
                {"error": result["message"]},
                status=status.HTTP_400_BAD_REQUEST,
            )


class PayPalWebhookView(APIView):
    """PayPal webhook endpoint"""

    permission_classes = [permissions.AllowAny]

    @extend_schema(
        tags=["Payments"],
        description="PayPal webhook endpoint",
        request=None,
        responses={200: None},
    )
    @monitor_performance(endpoint_name='paypal_webhook')
    def post(self, request):
        # Add Sentry context
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("payment_gateway", "paypal")
            scope.set_tag("operation", "webhook")
            scope.set_tag("webhook_id", request.headers.get("PayPal-Transmission-Id", "unknown"))

        headers = {
            "PayPal-Transmission-Id": request.headers.get(
                "PayPal-Transmission-Id"
            ),
            "PayPal-Transmission-Time": request.headers.get(
                "PayPal-Transmission-Time"
            ),
            "PayPal-Cert-Url": request.headers.get("PayPal-Cert-Url"),
            "PayPal-Auth-Algo": request.headers.get("PayPal-Auth-Algo"),
            "PayPal-Transmission-Sig": request.headers.get(
                "PayPal-Transmission-Sig"
            ),
        }

        result = PayPalPaymentService.process_webhook(
            request.data, headers, request.body
        )

        if result.get("success"):
            # Track successful webhook
            event_type = result.get('event_type', 'unknown')
            paypal_payment_total.labels(status=f'webhook_{event_type}').inc()

            # Send to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_tag("webhook_event", event_type)
                scope.set_level("info")
                sentry_sdk.capture_message(
                    f"PayPal webhook received: {event_type}",
                    level="info"
                )

            return Response({"status": "received"}, status=status.HTTP_200_OK)
        else:
            error = result.get("error", "Processing failed")
            logger.error(f"PayPal webhook processing failed: {error}")

            # Send failure to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_tag("webhook_error", error)
                scope.set_level("error")
                sentry_sdk.capture_message(
                    f"PayPal webhook failed: {error}",
                    level="error"
                )

            return Response(
                {"error": error},
                status=status.HTTP_400_BAD_REQUEST,
            )


class PaymentHistoryView(APIView):
    """Get user's payment history"""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        tags=["Payments"],
        description="Get user's payment history",
        responses={200: PaymentSerializer(many=True)},
    )
    @monitor_performance(endpoint_name='payment_history')
    def get(self, request):
        payments = PaymentService.get_user_payments(request.user)
        serializer = PaymentSerializer(payments, many=True)
        return Response(serializer.data)


class InitiateRefundView(APIView):
    """Initiate refund for a payment"""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        tags=["Payments"],
        description="Initiate refund for a payment",
        request=RefundSerializer,
        responses={200: None},
    )
    @monitor_performance(endpoint_name='initiate_refund')
    @circuit_breaker(service_name='refund')
    def post(self, request, payment_id):
        payment = PaymentService.get_payment(payment_id)

        # Add Sentry context
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("operation", "refund")
            scope.set_tag("payment_id", str(payment.id))
            scope.set_tag("user_id", str(request.user.id))
            scope.set_tag("payment_gateway", payment.gateway)

        serializer = RefundSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        result = RefundService.process_refund(
            payment=payment,
            amount=serializer.validated_data["amount"],
            reason=serializer.validated_data["reason"],
            user=request.user,
        )

        if result["success"]:
            # Send to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_tag("refund_status", "success")
                scope.set_level("info")
                sentry_sdk.capture_message(
                    f"Refund processed for payment {payment.id}",
                    level="info"
                )

            return Response(
                {
                    "message": result["message"],
                    "refund_id": result.get("refund_id"),
                },
                status=status.HTTP_200_OK,
            )
        else:
            # Send failure to Sentry
            with sentry_sdk.push_scope() as scope:
                scope.set_tag("refund_status", "failed")
                scope.set_tag("error_message", result["message"])
                scope.set_level("error")
                sentry_sdk.capture_message(
                    f"Refund failed for payment {payment.id}: {result['message']}",
                    level="error"
                )

            return Response(
                {"error": result["message"]},
                status=status.HTTP_400_BAD_REQUEST,
            )
