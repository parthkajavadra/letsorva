from django.urls import path

from . import views

urlpatterns = [
    path("<str:number>/invoice/", views.my_document, {"kind": "invoice"}, name="my-invoice"),
    path("<str:number>/credit-note/", views.my_document, {"kind": "credit_note"}, name="my-credit-note"),
]
