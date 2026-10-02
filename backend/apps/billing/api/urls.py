from django.urls import path

from . import views

urlpatterns = [
    path("me/dashboard", views.DashboardView.as_view(), name="me-dashboard"),
    path("me/invoices", views.InvoicesView.as_view(), name="me-invoices"),
    path("billing/checkout", views.CheckoutView.as_view(), name="billing-checkout"),
    path("billing/portal", views.PortalView.as_view(), name="billing-portal"),
    path("subscription/cancel", views.CancelView.as_view(), name="subscription-cancel"),
    path("subscription/resume", views.ResumeView.as_view(), name="subscription-resume"),
    path("subscription/change", views.ChangeView.as_view(), name="subscription-change"),
    path("billing/webhooks/<slug:provider>", views.WebhookView.as_view(), name="billing-webhook"),
]
