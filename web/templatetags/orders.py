from django import template

from orders.models import Order

register = template.Library()


@register.simple_tag
def orders_to_ship():
    """How many orders are paid but not shipped yet."""
    return Order.objects.filter(status=Order.Status.PAID).count()
