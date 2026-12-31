"""Run with: manage.py check --deploy. Lists what is still missing before the store can open."""
from django.conf import settings
from django.core.checks import Error, Warning, register
from django.db import DatabaseError

from billing.gst import valid_gstin

from .models import current_store


@register(deploy=True)
def ready_to_launch(app_configs, **kwargs):
    try:
        store = current_store()
    except DatabaseError:  # the tables don't exist yet
        store = settings.STORE
    needed = [
        (settings.SITE_URL.startswith("https://"), "Set SITE_URL to your https:// address."),
        (settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET, "Set the Razorpay keys. Without them nobody can pay."),
        (settings.RAZORPAY_WEBHOOK_SECRET, "Set RAZORPAY_WEBHOOK_SECRET. Without it, a payment is missed if the customer closes the page."),
        (settings.EMAIL_HOST, "Set the EMAIL_ settings. Without them no order or password emails are sent."),
        (settings.DATABASES["default"]["ENGINE"].endswith("postgresql"), "Set DATABASE_URL to a PostgreSQL database."),
        (all(store[k] for k in ("legal_name", "address", "email", "phone", "grievance_officer")),
         "Fill in Store details in the panel. They appear on the contact and policy pages."),
        (settings.POLICIES_REVIEWED, "Read the pages in web/templates/web/info/, change them to match your business, then set POLICIES_REVIEWED=1."),
    ]
    errors = [Error(message, id=f"letsorva.E{n:03}") for n, (ok, message) in enumerate(needed, 1) if not ok]
    if settings.RAZORPAY_KEY_ID.startswith("rzp_test"):
        errors.append(Warning("Razorpay is in test mode, so no real money will arrive.", id="letsorva.W001"))
    if not store["gstin"]:
        errors.append(Warning("The GST number is empty, so invoices show no GST. That is right only if you aren't registered.", id="letsorva.W004"))
    elif not valid_gstin(store["gstin"]):
        errors.append(Error("That isn't a valid GST number.", id="letsorva.E008"))
    if not (settings.SHIPROCKET_EMAIL and settings.SHIPROCKET_PASSWORD):
        errors.append(Warning("Shiprocket isn't connected, so you book couriers yourself and type in the tracking number.", id="letsorva.W002"))
    elif not settings.SHIPROCKET_WEBHOOK_TOKEN:
        errors.append(Warning("Set SHIPROCKET_WEBHOOK_TOKEN. Without it, parcel updates arrive hours late.", id="letsorva.W003"))
    return errors
