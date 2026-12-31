from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.accounting.models import ApiRequestNonce


class Command(BaseCommand):
    help = 'Delete expired API nonce reservations; preserve request and accounting history.'

    def handle(self, *args, **options):
        count, _ = ApiRequestNonce.objects.filter(expires_at__lte=timezone.now()).delete()
        self.stdout.write(f'Deleted {count} expired nonce reservations.')
