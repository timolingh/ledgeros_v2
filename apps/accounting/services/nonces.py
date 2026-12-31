"""Request replay reservations commit before downstream authorization/accounting."""
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounting.models import ApiRequestNonce

NONCE_RETENTION = timedelta(minutes=15)


class NonceAlreadyUsed(Exception):
    pass


@transaction.atomic(durable=True)
def reserve_api_nonce(*, client_id: str, nonce: str) -> None:
    # Durable prevents accidental placement inside a rollbackable business transaction.
    now = timezone.now()
    expires_at = now + NONCE_RETENTION
    if ApiRequestNonce.objects.filter(client_id=client_id, nonce=nonce, expires_at__lte=now).update(
        reserved_at=now, expires_at=expires_at
    ):
        return
    try:
        with transaction.atomic():
            ApiRequestNonce.objects.create(client_id=client_id, nonce=nonce, reserved_at=now, expires_at=expires_at)
    except IntegrityError:
        raise NonceAlreadyUsed from None
