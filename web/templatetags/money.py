from decimal import Decimal

from django import template

register = template.Library()


@register.filter
def rupees(amount):
    """1234567.5 becomes ₹12,34,567.50, and 499 becomes ₹499. Matches money() in ui.js."""
    if Decimal(amount) < 0:
        return "-" + rupees(-Decimal(amount))
    whole, paise = f"{Decimal(amount):.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return "₹" + ",".join([*groups, tail]) + ("" if paise == "00" else f".{paise}")


@register.filter
def percent(rate):
    """2.50 becomes 2.5% and 18.00 becomes 18%."""
    return f"{rate:f}".rstrip("0").rstrip(".") + "%" if "." in f"{rate:f}" else f"{rate:f}%"
