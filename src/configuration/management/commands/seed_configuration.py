from django.core.management.base import BaseCommand

from src.configuration.services import seed_defaults


class Command(BaseCommand):
    help = "Create English/USD defaults without overwriting existing settings."

    def handle(self, *args, **options):
        seed_defaults()
        self.stdout.write(self.style.SUCCESS("Configuration defaults ready."))
