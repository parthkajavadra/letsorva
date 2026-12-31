"""The page where the owner types the business name, address and phone."""
from django.contrib import messages
from django.shortcuts import redirect, render

from web.models import FIELDS, StoreDetails, current_store

from .access import staff_only
from .forms import StoreForm


@staff_only("web.change_storedetails")
def store_details(request):
    store = current_store()
    form = StoreForm(request.POST or None, instance=StoreDetails.objects.first(), initial={name: store[name] for name in FIELDS})
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Store details saved.")
        return redirect("panel-store")
    return render(request, "panel/store.html", {"title": "Store details", "form": form})
