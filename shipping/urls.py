from django.urls import path

from . import api

urlpatterns = [
    path("updates/", api.ParcelUpdateView.as_view(), name="parcel-updates"),
]
