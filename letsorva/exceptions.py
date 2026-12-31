from rest_framework.exceptions import APIException


class Conflict(APIException):
    """409: the request is valid, but the current state doesn't allow it (e.g. sold out)."""

    status_code = 409
    default_detail = "This conflicts with the current state."
    default_code = "conflict"
