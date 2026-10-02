"""docs/05 §2.8–2.9: dashboard, invoices, checkout, portal, cancel/change, provider webhooks."""

import uuid

from django.urls import reverse
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api.pagination import CursorPagination
from apps.core.exceptions import DomainError
from apps.core.subjects import get_subject
from apps.subscriptions import selectors as subscriptions
from apps.subscriptions.api.views import EntitlementsOut, MoneyOut, entitlements_payload, languages

from .. import selectors, services
from ..providers.base import SignatureError


def _private(response: Response) -> Response:
    response["Cache-Control"] = "private, no-store"
    return response


class InvoiceOut(serializers.Serializer):
    id = serializers.CharField(source="public_id")
    number = serializers.CharField()
    status = serializers.CharField()
    amount_due = serializers.SerializerMethodField()
    amount_paid = serializers.SerializerMethodField()
    issued_at = serializers.DateTimeField(allow_null=True)
    paid_at = serializers.DateTimeField(allow_null=True)
    hosted_url = serializers.CharField()

    def get_amount_due(self, invoice) -> dict:
        return MoneyOut({"amount": invoice.amount_due, "currency": invoice.currency}).data

    def get_amount_paid(self, invoice) -> dict:
        return MoneyOut({"amount": invoice.amount_paid, "currency": invoice.currency}).data


class SubscriptionOut(serializers.Serializer):
    id = serializers.CharField(source="public_id")
    status = serializers.CharField()
    plan = serializers.CharField(source="plan_version.plan.code")
    price = serializers.CharField(source="price.public_id", allow_null=True)
    current_period_end = serializers.DateTimeField(allow_null=True)
    cancel_at_period_end = serializers.BooleanField()
    trial_end = serializers.DateTimeField(allow_null=True)


class DashboardOut(serializers.Serializer):
    entitlements = EntitlementsOut()
    subscription = SubscriptionOut(allow_null=True)
    invoices = InvoiceOut(many=True)
    can_manage_billing = serializers.BooleanField()


class CheckoutIn(serializers.Serializer):
    price = serializers.CharField(max_length=40)


class CheckoutOut(serializers.Serializer):
    checkout_url = serializers.URLField()
    provider = serializers.CharField()


class PortalOut(serializers.Serializer):
    portal_url = serializers.URLField()


class ChangeIn(serializers.Serializer):
    price = serializers.CharField(max_length=40)


class DashboardView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: DashboardOut})
    def get(self, request):
        user = request.user
        data = {
            "entitlements": entitlements_payload(get_subject(request), languages(request)),
            "subscription": subscriptions.active_subscription(user.pk),
            "invoices": selectors.user_invoices(user)[:5],
            "can_manage_billing": selectors.has_customer(user),
        }
        return _private(Response(DashboardOut(data).data))


class InvoicesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: InvoiceOut(many=True)})
    def get(self, request):
        pager = CursorPagination()
        self.cursor_ordering = ("-created_at", "-id")
        page = pager.paginate_queryset(selectors.user_invoices(request.user), request, view=self)
        return _private(pager.get_paginated_response(InvoiceOut(page, many=True).data))


def _return_urls(request) -> tuple[str, str]:
    back = request.build_absolute_uri(reverse("website:account_billing_return"))
    return f"{back}?checkout={{CHECKOUT_SESSION_ID}}", request.build_absolute_uri(reverse("website:pricing"))


class CheckoutView(APIView):
    """F7: returns the provider's checkout page; paid access begins only after the provider's webhook."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        request=CheckoutIn,
        responses={201: CheckoutOut},
        parameters=[OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER, required=True)],
    )
    def post(self, request):
        data = CheckoutIn(data=request.data)
        data.is_valid(raise_exception=True)
        key = request.headers.get("Idempotency-Key", "")
        try:
            uuid.UUID(key)
        except ValueError:
            raise DomainError("VALIDATION_ERROR", fields={"Idempotency-Key": ["required_uuid"]}) from None
        success, cancel = _return_urls(request)
        attempt = services.start_checkout(user=request.user, price_public_id=data.validated_data["price"],
                                          idempotency_key=key, success_url=success, cancel_url=cancel)  # fmt: skip
        return _private(Response(CheckoutOut({"checkout_url": attempt.checkout_url, "provider": attempt.provider}).data,
                                 status=201))  # fmt: skip


class PortalView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={200: PortalOut})
    def post(self, request):
        back = request.build_absolute_uri(reverse("website:account_billing"))
        url = services.portal_url(user=request.user, return_url=back)
        return _private(Response(PortalOut({"portal_url": url}).data))


class CancelView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={200: SubscriptionOut})
    def post(self, request):
        sub = services.cancel_subscription(user=request.user, request=request._request)
        return _private(Response(SubscriptionOut(sub).data))


class ResumeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={200: SubscriptionOut})
    def post(self, request):
        sub = services.resume_subscription(user=request.user, request=request._request)
        return _private(Response(SubscriptionOut(sub).data))


class ChangeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=ChangeIn, responses={200: SubscriptionOut})
    def post(self, request):
        data = ChangeIn(data=request.data)
        data.is_valid(raise_exception=True)
        sub = services.change_subscription(user=request.user, price_public_id=data.validated_data["price"],
                                           request=request._request)  # fmt: skip
        return _private(Response(SubscriptionOut(sub).data))


class WebhookView(APIView):
    """POST /billing/webhooks/{provider}: raw body, provider signature; 200 once durably stored (ADR-017)."""

    permission_classes = [AllowAny]
    authentication_classes: list = []  # no session/CSRF: the provider signature is the authentication
    throttle_classes: list = []

    @extend_schema(request=None, responses={200: None})
    def post(self, request, provider):
        try:
            services.handle_webhook(provider=provider, raw_body=request.body, headers=request.headers)
        except SignatureError:
            raise DomainError("PERMISSION_DENIED", details={"signature": "invalid"}) from None
        return Response(status=200)
