import hmac
import logging

from django.conf import settings
from drf_spectacular.utils import extend_schema
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from .couriers import read_update
from .models import Shipment
from .services import apply_update

logger = logging.getLogger(__name__)


class ParcelUpdateView(APIView):
    """
    Shiprocket's server tells our server where a parcel is. There is no login: only Shiprocket
    and we know the token. Its address may not contain "shiprocket", "sr" or "kr" (their rule).
    """

    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    @extend_schema(exclude=True)
    def post(self, request):
        expected, given = settings.SHIPROCKET_WEBHOOK_TOKEN, request.headers.get("X-Api-Key", "")
        if not expected or not hmac.compare_digest(expected.encode(), given.encode()):
            logger.warning("Rejected a parcel update with a wrong token.")
            return Response({"detail": "Wrong token."}, status=401)

        data = request.data if isinstance(request.data, dict) else {}
        update = read_update(data.get("shipment_status_id"), data.get("shipment_status"), data.get("scans"))
        shipment = Shipment.objects.filter(provider="shiprocket", awb=str(data.get("awb") or "-"), state=Shipment.State.BOOKED).first()
        if update and shipment:
            apply_update(shipment, update)
        # Unknown parcels get "OK" too: Shiprocket's own test uses a made-up one.
        return Response({"detail": "OK"})
