import hashlib
import hmac
from collections.abc import Callable
from dataclasses import dataclass

from django.conf import settings
from django.utils import timezone

from .enums import SubjectType


@dataclass(frozen=True)
class Subject:
    type: str
    id: int


# Guest → user merge (docs/07 F4). Apps owning subject rows (favorites, looks, try-on, usage …) register a
# transfer in AppConfig.ready(), so accounts never imports them (docs/01 §5 dependency direction).
Transfer = Callable[[Subject, Subject], int]  # (source, target) -> rows moved; keep target rows on conflict
_TRANSFERS: dict[str, Transfer] = {}


def register_subject_transfer(name: str, transfer: Transfer) -> None:
    _TRANSFERS[name] = transfer


def transfer_subject(source: Subject, target: Subject) -> dict[str, int]:
    """Runs every registered transfer; call inside the caller's transaction."""
    return {name: transfer(source, target) for name, transfer in sorted(_TRANSFERS.items())}


def subject_hash(subject: "Subject | None") -> str:
    """Pseudonymous: an HMAC of the user/guest with a monthly salt, never the id itself (docs/09)."""
    if subject is None:
        return ""
    key = f"{settings.SECRET_KEY}:{timezone.now():%Y-%m}".encode()
    return hmac.new(key, f"{subject.type}:{subject.id}".encode(), hashlib.sha256).hexdigest()


def get_subject(request) -> Subject | None:
    """The actor owning usage/results: a signed-in user, else the guest set by accounts.GuestMiddleware (ADR-005)."""
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        return Subject(SubjectType.USER, user.pk)
    guest = getattr(request, "guest", None)
    if guest is not None:
        return Subject(SubjectType.GUEST, guest.pk)
    return None
