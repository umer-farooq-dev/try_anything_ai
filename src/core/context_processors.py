from django.db import OperationalError, ProgrammingError

from .models import Application


def application(request):
    try:
        app = Application.objects.filter(is_active=True).first()
    except (OperationalError, ProgrammingError):
        app = None
    return {'app': app}
