"""
The arithmetic of GST, with no database. The rule numbers are those of the CGST Rules, 2017.
"""
import re
from decimal import ROUND_HALF_UP, Decimal

from orders.states import STATES

PAISA = Decimal("0.01")
# Here the state's half of the tax is called UTGST instead of SGST.
UNION_TERRITORIES = {"04", "26", "31", "35", "38"}
_DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def valid_gstin(gstin):
    """Checks the pattern, the state, and the last character, which is calculated from the others."""
    if not re.fullmatch(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]", gstin) or gstin[:2] not in STATES:
        return False
    total = 0
    for position, letter in enumerate(gstin[:14]):
        value = _DIGITS.index(letter) * (position % 2 + 1)
        total += value // 36 + value % 36
    return gstin[14] == _DIGITS[-total % 36]


def split_tax(price, rate, interstate):
    """
    Takes the tax out of a price that includes it (rule 35). Returns taxable, CGST, SGST, IGST,
    which always add up to exactly the price.

    Within one state the tax is shared: half CGST, half SGST. Between states it is all IGST.
    """
    def tax(percent):
        return (price * percent / (100 + rate)).quantize(PAISA, ROUND_HALF_UP)

    half, whole = (Decimal(0), tax(rate)) if interstate else (tax(rate / 2), Decimal(0))
    return price - 2 * half - whole, half, half, whole


def share_delivery(charge, goods):
    """
    Delivery is taxed like the goods it belongs to. With several rates in one order, each rate
    gets a part of the charge in proportion to its goods. goods is {rate: value}.
    """
    total, left, shares = sum(goods.values()), charge, {}
    for index, (rate, value) in enumerate(sorted(goods.items())):
        last = index == len(goods) - 1
        shares[rate] = left if last else (charge * value / total).quantize(PAISA, ROUND_HALF_UP)
        left -= shares[rate]
    return shares


def financial_year(day):
    """April to March: 5 Jan 2027 is in "26-27"."""
    first = day.year if day.month >= 4 else day.year - 1
    return f"{first % 100:02}-{(first + 1) % 100:02}"
