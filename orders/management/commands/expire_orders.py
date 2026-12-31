from django.core.management.base import BaseCommand

from orders.services import expire_unpaid_orders


class Command(BaseCommand):
    help = "Cancels unpaid orders past the time limit and returns their stock. Run every few minutes."

    def handle(self, *args, **options):
        self.stdout.write(f"Cancelled {expire_unpaid_orders()} unpaid order(s).")
