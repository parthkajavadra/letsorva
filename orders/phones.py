import re


def mobile_number(text):
    """The 10 digits of an Indian mobile number, from "+91 98765 43210" or "098765 43210". None if it isn't one."""
    match = re.fullmatch(r"(?:\+?91|0)?([6-9][0-9]{9})", re.sub(r"[ -]", "", text))
    return match and match[1]
