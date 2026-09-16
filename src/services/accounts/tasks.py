from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from src.configuration.audit import AuditEvent

from .models import AccountDeletionRequest


@shared_task(ignore_result=False)
def process_due_account_deletions():
    """Permanently delete accounts whose explicit cooling-off period elapsed."""
    deleted = 0
    due_ids = list(
        AccountDeletionRequest.objects.filter(
            status=AccountDeletionRequest.Status.SCHEDULED,
            scheduled_for__lte=timezone.now(),
        ).order_by("scheduled_for").values_list("pk", flat=True)[: settings.ACCOUNT_DELETION_BATCH_SIZE]
    )
    for request_id in due_ids:
        with transaction.atomic():
            deletion = AccountDeletionRequest.objects.select_for_update().select_related("user").filter(
                pk=request_id,
                status=AccountDeletionRequest.Status.SCHEDULED,
                scheduled_for__lte=timezone.now(),
            ).first()
            if deletion is None:
                continue
            user = deletion.user
            AuditEvent.objects.create(
                actor_id_snapshot=str(user.pk),
                action="account.deletion_completed",
                target=f"user:{user.pk}",
                outcome="success",
            )
            user.delete()
            deleted += 1
    return {"deleted": deleted}
