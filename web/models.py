from django.conf import settings
from django.db import models


class StoreDetails(models.Model):
    """Your business, as typed in the panel. There is only ever one row."""

    legal_name = models.CharField(max_length=120)
    address = models.TextField(max_length=250)
    phone = models.CharField(max_length=20)
    email = models.EmailField(blank=True)
    gstin = models.CharField(max_length=15, blank=True)
    grievance_officer = models.CharField(max_length=120, blank=True)

    class Meta:
        verbose_name_plural = "store details"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def __str__(self):
        return self.legal_name


FIELDS = ["legal_name", "address", "phone", "email", "gstin", "grievance_officer"]


def current_store():
    """What was saved in the panel. Until then, the STORE_ values from .env."""
    saved = StoreDetails.objects.filter(pk=1).values(*FIELDS).first()
    return {**settings.STORE, **(saved or {})}
