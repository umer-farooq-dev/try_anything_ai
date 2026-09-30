from .models import AuditEvent


def audit_events():
    return AuditEvent.objects.order_by("-created_at", "-id")
