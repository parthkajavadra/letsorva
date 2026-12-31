"""
The numbers behind the dashboard and the sales report.

A sale is an order that was paid and not cancelled or returned. It counts on the day it was placed.
"""
import calendar
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Avg, Count, DecimalField, F, Sum
from django.db.models.functions import TruncDate, TruncMonth
from django.utils import timezone

from orders.models import Order, OrderItem
from payments.models import Payment

SOLD = [Order.Status.PAID, Order.Status.SHIPPED, Order.Status.DELIVERED]
PERIODS = {"today": "Today", "7": "Last 7 days", "30": "Last 30 days", "month": "This month", "last-month": "Last month"}


def read_period(params):
    """Turns ?period= or ?from=&to= into (first day, last day, chosen period)."""
    today = timezone.localdate()
    try:
        first, last = date.fromisoformat(params.get("from", "")), date.fromisoformat(params.get("to", ""))
        if first <= last and (last - first).days <= 366 * 5:
            return first, last, "custom"
    except ValueError:
        pass
    period = params.get("period")
    if period == "today":
        return today, today, period
    if period == "7":
        return today - timedelta(days=6), today, period
    if period == "month":
        return today.replace(day=1), today, period
    if period == "last-month":
        last = today.replace(day=1) - timedelta(days=1)
        return last.replace(day=1), last, period
    return today - timedelta(days=29), today, "30"


def orders_between(first, last):
    return Order.objects.filter(created_at__date__gte=first, created_at__date__lte=last)


def summary(first, last):
    placed = orders_between(first, last)
    numbers = placed.filter(status__in=SOLD).aggregate(
        orders=Count("pk"), sales=Sum("total"), delivery=Sum("shipping"), average=Avg("total")
    )
    numbers = {name: value or 0 for name, value in numbers.items()}
    numbers["products"] = numbers["sales"] - numbers["delivery"]
    numbers["units"] = OrderItem.objects.filter(order__in=placed.filter(status__in=SOLD)).aggregate(n=Sum("quantity"))["n"] or 0
    refunds = Payment.objects.filter(order__in=placed, status__in=[Payment.Status.REFUND_DUE, Payment.Status.REFUNDED])
    numbers["refunds"] = refunds.aggregate(total=Sum("amount"))["total"] or 0
    return numbers


def sales_over_time(first, last):
    """One row per day, or per month for long periods. Days without sales are included as zero."""
    monthly = (last - first).days > 61
    step = TruncMonth("created_at") if monthly else TruncDate("created_at")
    found = {}
    for row in orders_between(first, last).filter(status__in=SOLD).annotate(step=step).values("step").annotate(
        orders=Count("pk"), sales=Sum("total")
    ).order_by("step"):
        key = timezone.localtime(row["step"]).date() if monthly else row["step"]
        found[key] = row

    rows, day = [], first.replace(day=1) if monthly else first
    while day <= last:
        row = found.get(day, {})
        rows.append({"day": day, "orders": row.get("orders", 0), "sales": row.get("sales") or Decimal(0)})
        day += timedelta(days=calendar.monthrange(day.year, day.month)[1] if monthly else 1)

    top = max(row["sales"] for row in rows)
    every = max(1, -(-len(rows) // 7))  # about seven dates under the chart, so they never overlap
    for index, row in enumerate(rows):
        row["height"] = int(row["sales"] * 100 / top) if top else 0
        row["label"] = index % every == 0
    return {"rows": rows, "top": top, "monthly": monthly}


def best_products(first, last):
    money = DecimalField(max_digits=14, decimal_places=2)
    return (
        OrderItem.objects.filter(order__in=orders_between(first, last).filter(status__in=SOLD))
        .values("product_name")
        .annotate(units=Sum("quantity"), sales=Sum(F("unit_price") * F("quantity"), output_field=money))
        .order_by("-sales", "product_name")
    )
