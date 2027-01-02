from datetime import timedelta

from django.db import migrations, models
from django.utils import timezone


def preserve_recent_nonces(apps, schema_editor):
    Request = apps.get_model('accounting', 'ApiRequestRecord')
    Nonce = apps.get_model('accounting', 'ApiRequestNonce')
    alias = schema_editor.connection.alias
    recent = Request.objects.using(alias).filter(created_at__gt=timezone.now() - timedelta(minutes=15))
    batch = []
    for request in recent.iterator(chunk_size=2000):
        batch.append(Nonce(client_id=request.client_id, nonce=request.nonce,
                           reserved_at=request.created_at, expires_at=request.created_at + timedelta(minutes=15)))
        if len(batch) == 2000:
            Nonce.objects.using(alias).bulk_create(batch)
            batch = []
    if batch:
        Nonce.objects.using(alias).bulk_create(batch)


class Migration(migrations.Migration):
    dependencies = [('accounting', '0012_bill_supplier_invoice_number')]

    operations = [
        migrations.CreateModel(
            name='ApiRequestNonce',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_id', models.CharField(max_length=128)),
                ('nonce', models.CharField(max_length=255)),
                ('reserved_at', models.DateTimeField()),
                ('expires_at', models.DateTimeField(db_index=True)),
            ],
            options={'constraints': [models.UniqueConstraint(fields=('client_id', 'nonce'), name='unique_reserved_nonce_per_client')]},
        ),
        migrations.RunPython(preserve_recent_nonces, migrations.RunPython.noop),
        migrations.RemoveConstraint(model_name='apirequestrecord', name='unique_api_request_nonce_per_client'),
    ]
