"""Infer only unambiguous source ownership/results; never repair ledger history."""
from copy import deepcopy

import django.db.models.deletion
from django.db import migrations, models


def preserve_source_results(apps, schema_editor):
    Event = apps.get_model('accounting', 'SyncEventRecord')
    Request = apps.get_model('accounting', 'ApiRequestRecord')
    Journal = apps.get_model('accounting', 'JournalEntry')
    alias = schema_editor.connection.alias
    for event in Event.objects.using(alias).all().iterator():
        requests = list(Request.objects.using(alias).filter(
            entity_id=event.entity_id, domain_object_type='SyncEventRecord',
            domain_object_id=str(event.pk),
        ).order_by('created_at', 'id'))
        if not requests or event.status not in ('received', 'processed'):
            continue
        clients = {r.client_id for r in requests}
        journals = {r.journal_entry_id for r in requests}
        if len(clients) != 1 or not requests[0].client_id or len(journals) != 1:
            continue
        first = requests[0]
        if first.idempotency_key != event.idempotency_key or first.response_status_code != 201:
            continue
        if any(r.event_type != 'sync.event_received' or r.request_hash != event.request_hash
               or r.response_status_code not in (200, 201) for r in requests):
            continue
        journal_id = first.journal_entry_id
        if event.status == 'processed':
            if not journal_id.isdecimal() or not Journal.objects.using(alias).filter(
                pk=int(journal_id), entity_id=event.entity_id, status__in=['posted', 'reversed'], source='api',
            ).exists():
                continue
        elif journal_id:
            continue
        expected = {
            'client_id': first.client_id,
            'sync_event': {
                'id': event.pk, 'source_system': event.source_system,
                'domain_event_type': event.domain_event_type, 'external_id': event.external_id,
                'source_object_type': event.source_object_type, 'source_object_id': event.source_object_id,
                'occurred_at': event.occurred_at.isoformat(), 'status': event.status,
            },
        }
        if journal_id:
            expected['journal_entry'] = {'id': int(journal_id), 'status': 'posted'}
        consistent = True
        for raw in [event.response_payload] + [r.response_payload for r in requests]:
            response = deepcopy(raw)
            if not isinstance(response, dict) or not isinstance(response.get('sync_event'), dict):
                consistent = False
                break
            # Older versions constructed this one field before posting.
            if response['sync_event'].get('status') not in ('received', event.status):
                consistent = False
                break
            response['sync_event']['status'] = event.status
            if response != expected:
                consistent = False
                break
        if consistent:
            Event.objects.using(alias).filter(pk=event.pk).update(
                owner_client_id=first.client_id, requires_review=False,
                journal_entry_id=int(journal_id) if journal_id else None,
                response_status_code=first.response_status_code, response_payload=expected,
            )


class Migration(migrations.Migration):
    dependencies = [('accounting', '0013_api_request_nonce')]

    operations = [
        migrations.AddField(model_name='synceventrecord', name='owner_client_id',
                            field=models.CharField(blank=True, default='', max_length=128)),
        migrations.AddField(model_name='synceventrecord', name='requires_review',
                            field=models.BooleanField(default=True)),
        migrations.AddField(model_name='synceventrecord', name='response_status_code',
                            field=models.PositiveSmallIntegerField(blank=True, null=True)),
        migrations.AddField(model_name='synceventrecord', name='journal_entry',
                            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                                    related_name='sync_events', to='accounting.journalentry')),
        migrations.RunPython(preserve_source_results, migrations.RunPython.noop),
        migrations.RemoveConstraint(model_name='synceventrecord', name='unique_sync_event_idempotency_per_source_event'),
    ]
