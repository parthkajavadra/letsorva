"""The customer's side of help requests. The owner answers them in the panel."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from orders.models import Order

from . import services
from .forms import AskForm, ReplyForm
from .models import HelpRequest


@login_required
def my_requests(request):
    mine = HelpRequest.objects.filter(order__user=request.user).select_related("order")
    return render(request, "support/list.html", {"title": "Help requests", "help_requests": mine})


@login_required
def new_request(request, number):
    # Someone else's order is a 404, which doesn't even confirm that it exists.
    order = get_object_or_404(Order, number=number, user=request.user)
    form = AskForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        help_request = services.ask(order, request.user, form.cleaned_data["reason"], form.cleaned_data["text"])
        messages.success(request, "Message sent. We'll email you when we reply.")
        return redirect("help-request", help_request.pk)
    return render(request, "support/new.html", {"title": "Get help with your order", "order": order, "form": form})


@login_required
def one_request(request, pk):
    help_request = get_object_or_404(HelpRequest.objects.select_related("order"), pk=pk, order__user=request.user)
    form = ReplyForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        services.customer_reply(help_request, request.user, form.cleaned_data["text"])
        messages.success(request, "Message sent. We'll email you when we reply.")
        return redirect("help-request", pk)
    return render(request, "support/detail.html", {"title": f"Help request {pk}", "help_request": help_request, "form": form})
