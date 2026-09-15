from django.conf import settings
from django.core.mail import send_mail
from django.db.models import F
from django.template.loader import render_to_string
from django.utils.html import strip_tags

from src.apps.whisper.models import EmailNotification


class NotificationService:

    def __init__(self, heading, description, obj=None, recipient_list=None, retry_id=None):
        self.recipient_list = recipient_list or []
        self.heading = heading
        self.obj = obj
        self.description = description
        self.retry_id = retry_id
        self.email_id = []

    def create_notification_record(self, emails, status='pending', template_name=None, error_message=None):
        notifications = []
        for recipient in emails:
            notification = EmailNotification(
                subject=self.heading,
                body=self.description,
                recipient=recipient,
                status=status,
                template_name=template_name or "",
                error_message=error_message or "",
            )
            if self.obj is not None:
                notification.content_object = self.obj
            notifications.append(notification)
        created_notifications = EmailNotification.objects.bulk_create(notifications)
        self.email_id.extend([obj.id for obj in created_notifications])

    def update_notification_record(self, ids, status, error_message=None):
        queryset = EmailNotification.objects.filter(id__in=ids)
        normalized_error = error_message or ""
        if status == 'failed':
            queryset.update(
                status=status,
                error_message=normalized_error,
                failed_attempts=F('failed_attempts') + 1
            )
        else:
            queryset.update(
                status=status,
                error_message=normalized_error
            )

    def send_email_notification_smtp(self, template, context, email=None):
        email_list = [email] if email else [user.email for user in self.recipient_list]
        if email_list:
            if not self.retry_id:
                self.create_notification_record(email_list, template_name=template)
            else:
                self.email_id.append(self.retry_id)

            try:
                html_message = render_to_string(template, context)
                plain_message = strip_tags(html_message)
                from_email = settings.DEFAULT_FROM_EMAIL
                send_mail(
                    self.heading,
                    plain_message,
                    from_email,
                    email_list,
                    html_message=html_message
                )
                self.update_notification_record(self.email_id, 'sent')
            except Exception as e:
                self.update_notification_record(self.email_id, 'failed', error_message=str(e))

    def send_email_notification(self, template, context, email=None):
        """Provider-neutral default: send through Django's configured SMTP backend."""
        return self.send_email_notification_smtp(template, context, email=email)

    def send_app_notification(self):
        pass

    def send_sms_notification(self):
        pass

    def send_push_notification(self):
        pass
