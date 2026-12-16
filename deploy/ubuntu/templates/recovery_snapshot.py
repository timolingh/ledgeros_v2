"""Read-only recovery fingerprint; it does not certify source accounting correctness."""
import hashlib
import json
import os
import sys

sys.path.insert(0, "/app")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "server_settings")
import django
django.setup()

from django.apps import apps
from django.db import connection, transaction
from apps.accounting.models import Account
from apps.accounting.selectors.balances import account_balance

result = {"tables": {}, "account_balances": []}
with transaction.atomic():
    with connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    for model in sorted(apps.get_app_config("accounting").get_models(), key=lambda m: m._meta.label):
        digest, count = hashlib.sha256(), 0
        for row in model.objects.order_by("pk").values().iterator(chunk_size=500):
            encoded = json.dumps(row, sort_keys=True, default=str, separators=(",", ":")).encode()
            digest.update(encoded + b"\n")
            count += 1
        result["tables"][model._meta.label] = {"count": count, "sha256": digest.hexdigest()}
    for account in Account.objects.order_by("pk"):
        result["account_balances"].append({"id": account.pk, "code": account.account_code, "active": account.is_active, "balance": str(account_balance(account))})
print(json.dumps(result, sort_keys=True, indent=2))
