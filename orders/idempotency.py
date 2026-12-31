"""
Idempotency: doing the same request twice has the same effect as doing it once.

The browser sends a random Idempotency-Key header with checkout. If the reply gets lost and the
browser tries again with the same key, it receives the first order again, not a second order.
"""
import hashlib
import json

from django.db import IntegrityError, transaction
from rest_framework.exceptions import APIException, ValidationError

from .models import IdempotencyKey


class KeyReused(APIException):
    status_code = 422
    default_detail = "This Idempotency-Key was already used for a different request."
    default_code = "idempotency_key_reused"


def get_key(request):
    key = request.headers.get("Idempotency-Key", "").strip()
    if not key or len(key) > 100:
        raise ValidationError({"detail": "Send an Idempotency-Key header (up to 100 characters)."})
    return key


def run_once(user, key, payload, action):
    """
    Runs action() the first time a key is seen and stores its result.
    Later calls with that key get the stored result.

    action() returns (status_code, body). Returns (status_code, body, replayed).
    """
    request_hash = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()

    # The key and everything action() does are saved together or not at all. So if checkout
    # fails (say, sold out), the key is released too and the customer can try again.
    with transaction.atomic():
        try:
            # The inner atomic() is a savepoint: a duplicate undoes only this insert.
            # If the same key is being processed right now, the insert waits for it to finish.
            with transaction.atomic():
                record = IdempotencyKey.objects.create(user=user, key=key, request_hash=request_hash)
        except IntegrityError:
            record = IdempotencyKey.objects.get(user=user, key=key)
            if record.request_hash != request_hash:
                raise KeyReused()
            return record.response_status, record.response_body, True

        status_code, body = action()
        record.response_status = status_code
        record.response_body = body
        record.save()
        return status_code, body, False
