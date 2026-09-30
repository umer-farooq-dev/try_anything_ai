"""In-house state machine helper (docs/06): every status change goes through transition()."""

from django.db import transaction

from .exceptions import InvalidStateTransition
from .services import record_audit


class StateMachine:
    def __init__(self, transitions: dict[str, set[str]], *, field: str = "status", action_prefix: str):
        self.transitions = transitions
        self.field = field
        self.action_prefix = action_prefix

    def can(self, current: str, to: str) -> bool:
        return to in self.transitions.get(current, set())

    def transition(self, obj, to: str, *, actor=None, reason: str = "", request=None):
        current = getattr(obj, self.field)
        if not self.can(current, to):
            raise InvalidStateTransition(details={"from": current, "to": to})
        with transaction.atomic():
            setattr(obj, self.field, to)
            fields = [self.field] + (["updated_at"] if hasattr(obj, "updated_at") else [])
            obj.save(update_fields=fields)
            record_audit(
                action=f"{self.action_prefix}.{to.lower()}",
                target_type=obj._meta.label_lower,
                target_public_id=getattr(obj, "public_id", ""),
                actor=actor,
                before={self.field: current},
                after={self.field: to, "reason": reason},
                request=request,
            )
        return obj
