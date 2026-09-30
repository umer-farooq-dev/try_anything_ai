from dataclasses import dataclass

from .enums import SubjectType


@dataclass(frozen=True)
class Subject:
    type: str
    id: int


def get_subject(request) -> Subject | None:
    """The actor owning usage/results: a signed-in user, else the guest set by accounts.GuestMiddleware (ADR-005)."""
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        return Subject(SubjectType.USER, user.pk)
    guest = getattr(request, "guest", None)
    if guest is not None:
        return Subject(SubjectType.GUEST, guest.pk)
    return None
