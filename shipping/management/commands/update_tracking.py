from django.core.management.base import BaseCommand

from shipping.services import check_all_tracking


class Command(BaseCommand):
    help = "Asks the courier service where the parcels are. Run it every few minutes."

    def handle(self, *args, **options):
        self.stdout.write(f"Checked {check_all_tracking()} parcels.")
