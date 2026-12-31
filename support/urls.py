from django.urls import path

from . import views

urlpatterns = [
    path("", views.my_requests, name="help"),
    path("new/<str:number>/", views.new_request, name="help-new"),
    path("<int:pk>/", views.one_request, name="help-request"),
]
