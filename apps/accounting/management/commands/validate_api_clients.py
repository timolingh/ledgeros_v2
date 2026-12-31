from django.core.management.base import BaseCommand, CommandError
from django.core.exceptions import ValidationError
from apps.accounting.services.api_ingestion import load_api_client_configs


class Command(BaseCommand):
    help = 'Validate client YAML, allowed vocabulary, and environment-backed HMAC secrets without printing secrets.'

    def add_arguments(self, parser):
        parser.add_argument('path', nargs='?')

    def handle(self, *args, **options):
        try:
            clients = load_api_client_configs(options['path'])
            if not clients:
                raise CommandError('Specify a registry path or LEDGEROS_API_CLIENTS_CONFIG.')
        except ValidationError as exc:
            raise CommandError('; '.join(exc.messages)) from None
        self.stdout.write(self.style.SUCCESS(f'Validated {len(clients)} API clients. HMAC is required for accounting reads and writes.'))
