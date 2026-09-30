import ipaddress

from .enums import ActorType
from .models import AuditEvent

REDACTED = "[REDACTED]"
_SENSITIVE = ("password", "token", "secret", "authorization", "cookie", "email", "key")


def redact(value):
    """Recursively replace values of sensitive keys (docs/09 §2 logs/audit rule)."""
    if isinstance(value, dict):
        return {
            k: REDACTED if any(word in str(k).lower() for word in _SENSITIVE) else redact(v) for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def ip_prefix(ip: str | None) -> str | None:
    """IPv4 /24 or IPv6 /48 — never the full address."""
    try:
        address = ipaddress.ip_address(ip or "")
    except ValueError:
        return None
    bits = 24 if address.version == 4 else 48
    return str(ipaddress.ip_network(f"{address}/{bits}", strict=False))


def record_audit(
    *,
    action: str,
    target_type: str,
    target_public_id: str = "",
    actor=None,
    actor_type: str | None = None,
    before: dict | None = None,
    after: dict | None = None,
    request=None,
) -> AuditEvent:
    if actor_type is None:
        if actor is None:
            actor_type = ActorType.SYSTEM
        else:
            actor_type = ActorType.STAFF if actor.is_staff else ActorType.USER
    return AuditEvent.objects.create(
        actor_type=actor_type,
        actor_id=getattr(actor, "pk", None),
        action=action,
        target_type=target_type,
        target_public_id=target_public_id,
        before=redact(before) if before is not None else None,
        after=redact(after) if after is not None else None,
        ip_prefix=ip_prefix(request.META.get("REMOTE_ADDR")) if request is not None else None,
        trace_id=getattr(request, "request_id", "") if request is not None else "",
    )
