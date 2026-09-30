from dataclasses import dataclass

from .enums import SubjectType


@dataclass(frozen=True)
class Subject:
    type: str
    id: int


def get_subject(request) -> Subject | None:
    """The actor owning usage/results: a signed-in user, or (from P2-T05) a guest session."""
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        return Subject(SubjectType.USER, user.pk)
    return None
