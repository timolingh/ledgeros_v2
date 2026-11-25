"""Isolated observations of current behavior, not acceptance of that behavior."""
from datetime import date
from decimal import Decimal as D
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from apps.accounting.models import *
from apps.accounting.services import *
from apps.accounting.services.api_ingestion import submit_sync_event, submit_credit_event, ApiClientConfig, load_api_client_configs
from apps.accounting.selectors.banking import bank_account_balance
from apps.accounting.services.writes import save_account

pytestmark = pytest.mark.django_db
DAY = date(2026, 5, 1)

@pytest.fixture
def setup():
    e = get_default_entity()
    create_accounting_period(start_date=date(2020, 1, 1), end_date=date(2099, 12, 31))
    a = {}
    for code, typ in [('1000','asset'), ('1100','asset'), ('1200','asset'), ('2000','liability'), ('4000','revenue'), ('5000','expense')]:
        a[code] = save_account(entity=e, account_code=code, name='Cash' if code=='1000' else code, type=typ, normal_balance=Account.expected_normal_balance(typ))
    c = Customer.objects.create(entity=e, customer_code='C', name='C', default_ar_account=a['1100'])
    v = Vendor.objects.create(entity=e, vendor_code='V', name='V', default_ap_account=a['2000'])
    return e,a,c,v

def invoice(s, number='I', total='100', line='100'):
    e,a,c,v=s
    i=Invoice.objects.create(entity=e, customer=c, invoice_number=number, external_invoice_number=number, external_source_client_id='review', date=DAY, due_date=DAY, total_amount=D(total))
    InvoiceLine.objects.create(invoice=i, account=a['4000'], amount=D(line))
    return i

def test_drilldown_and_deactivation(setup):
    e,a,c,v=setup
    je=create_and_post_journal_entry(entry_date=DAY, description='sale', lines=[JournalLineInput('1000','debit','100'),JournalLineInput('4000','credit','100')])
    reverse_journal_entry(entry=je,reversal_date=DAY)
    pl=generate_profit_and_loss(start_date=DAY,end_date=DAY)
    detail=generate_report_drilldown(report_type='profit_and_loss',account_code='4000',start_date=DAY,end_date=DAY)
    assert pl['totals']['revenue']=='0.00' and detail['total_amount']=='200.00'
    create_and_post_journal_entry(entry_date=DAY,description='new sale',lines=[JournalLineInput('1000','debit','100'),JournalLineInput('4000','credit','100')])
    save_account(account=a['1000'],account_code='1000',name='Cash',type='asset',normal_balance='debit',is_active=False)
    bs=generate_balance_sheet(as_of=DAY)
    assert bs['totals']['difference']=='-100.00'
    print('OBS drilldown: revenue=0 detail=200; deactivated cash: balance-sheet difference=-100')

def test_post_revalidates_only_balance(setup):
    e,a,c,v=setup
    je=create_draft_journal_entry(entry_date=DAY,description='draft',lines=[JournalLineInput('1000','debit','10'),JournalLineInput('4000','credit','10')])
    save_account(account=a['4000'],account_code='4000',name='4000',type='revenue',normal_balance='credit',is_active=False)
    posted=post_journal_entry(entry=je)
    assert posted.status=='posted'
    print('OBS posting accepts account deactivated after draft creation')

def test_sync_new_key_posts_twice(setup):
    from datetime import datetime, timezone
    p=dict(source_system='source',domain_event_type='sale',external_id='one',source_object_type='sale',source_object_id='one',occurred_at=datetime(2026,5,1,tzinfo=timezone.utc),payload={'accounting_entries':[{'account_code':'1000','direction':'debit','amount':'10'},{'account_code':'4000','direction':'credit','amount':'10'}]})
    for key in ('one','two'):
        submit_sync_event(client_id='review',idempotency_key=key,nonce=key,payload=p)
    assert SyncEventRecord.objects.count()==1 and JournalEntry.objects.count()==2
    print('OBS one sync external event + two keys => two posted journals')

def test_invoice_application_integrity(setup):
    e,a,c,v=setup
    i=invoice(setup)
    p=Payment.objects.create(entity=e,source_type='invoice',source_id=i.pk,amount=D('60'),payment_date=DAY,account=a['1000'])
    for _ in range(2):
        apply_payment_to_invoice(payment=p,invoice=i,applied_amount=D('60'))
    assert i.outstanding_balance()==D('-20')
    print('OBS draft invoice accepts same 60 payment twice; outstanding=-20')

def test_bill_payment_reuse(setup):
    e,a,c,v=setup
    b=Bill.objects.create(entity=e,vendor=v,bill_number='B',date=DAY,due_date=DAY,total_amount=D('200'))
    BillLine.objects.create(bill=b,account=a['5000'],amount=D('200'))
    post_bill(bill=b)
    p=Payment.objects.create(entity=e,source_type='bill',source_id=b.pk,amount=D('60'),payment_date=DAY,account=a['1000'])
    for _ in range(2):
        apply_payment_to_bill(payment=p,bill=b,applied_amount=D('60'))
    assert b.outstanding_balance()==D('80')
    print('OBS same 60 bill payment applied twice => 120 settled')

def test_header_total_and_credit_limits(setup):
    i=invoice(setup,total='100',line='80')
    je=post_invoice(invoice=i)
    assert je.total_debits==D('80') and i.outstanding_balance()==D('100')
    credit,ce=issue_customer_credit(invoice=i,amount=D('150'))
    assert i.outstanding_balance()==D('-50')
    print('OBS header=100 posts=80; credit=150 permitted => outstanding=-50')

def test_refund_date_and_cash(setup):
    i=invoice(setup)
    post_invoice(invoice=i)
    status,p=submit_credit_event(client_id='review',idempotency_key='refund',nonce='refund',event_type='refund.post_requested',payload={'source_type':'invoice','source_reference':'I','credit_date':DAY,'amount':D('10'),'reason':'review'})
    je=JournalEntry.objects.get(pk=p['journal_entry']['id'])
    assert not je.lines.filter(account__account_code='1000').exists()
    assert je.date==date.today()
    print('OBS refund has no cash line; supplied credit_date ignored; uses current date')

def test_cash_recognition_mixed_lines_and_reversal(setup):
    e,a,c,v=setup
    b=Bill.objects.create(entity=e,vendor=v,bill_number='B',date=DAY,due_date=DAY,total_amount=D('100'))
    BillLine.objects.create(bill=b,account=a['1200'],amount=D('80'))
    BillLine.objects.create(bill=b,account=a['5000'],amount=D('20'))
    post_bill(bill=b)
    p=Payment.objects.create(entity=e,source_type='bill',source_id=b.pk,amount=D('100'),payment_date=DAY,account=a['1000'])
    app,je=apply_payment_to_bill(payment=p,bill=b,applied_amount=D('100'))
    reverse_journal_entry(entry=je,reversal_date=DAY)
    pl=generate_profit_and_loss(start_date=DAY,end_date=DAY,basis='cash')
    assert pl['totals']['expense']=='100.00'
    print('OBS mixed bill asset80/expense20 => cash expense100; remains100 after payment reversal')

def test_bank_balance_after_reversal(setup):
    e,a,c,v=setup
    bank=save_bank_account(entity=e,name='bank',account_number='one',bank_name='local',ledger_account=a['1000'])
    tx=record_bank_transaction(bank_account=bank,transaction_date=DAY,amount=D('100'),transaction_type='deposit',offset_account=a['4000'])
    reverse_journal_entry(entry=tx.journal_entry,reversal_date=DAY)
    assert bank_account_balance(bank)==D('100') and a['1000'].posted_balance()==D('0')
    print('OBS reversed bank deposit: bank balance100, GL cash0')

def test_nonstaff_api_and_api_key_write(setup,monkeypatch):
    import apps.accounting.api.authentication as auth
    e,a,c,v=setup
    client=APIClient()
    u=get_user_model().objects.create_user(username='unprivileged',password='review')
    client.force_authenticate(user=u)
    response=client.post('/api/v1/accounts/',{'account_code':'9999','name':'unprivileged write','type':'asset','normal_balance':'debit'},format='json')
    assert response.status_code==201
    client.force_authenticate(user=None)
    config=ApiClientConfig('review',True,'REVIEW_SECRET',('customers',),('customer.upsert_requested',),'REVIEW_KEY')
    monkeypatch.setattr(auth,'get_api_client_config',lambda _:config)
    monkeypatch.setenv('REVIEW_KEY','disposable')
    response=client.post('/api/v1/customers/',{'customer_code':'NEW','name':'NEW','default_ar_account_code':'1100'},format='json',HTTP_X_LEDGEROS_CLIENT_ID='review',HTTP_X_LEDGEROS_API_KEY='disposable',HTTP_IDEMPOTENCY_KEY='keyonly')
    assert response.status_code==201
    print('OBS nonstaff/no-permission user can create GL account; API-key-only customer write succeeds')

def test_period_mutation_and_account_reclassification(setup):
    e,a,c,v=setup
    i=invoice(setup)
    post_invoice(invoice=i)
    save_account(account=a['4000'],account_code='4000',name='reclassified',type='liability',normal_balance='credit')
    pl=generate_profit_and_loss(start_date=DAY,end_date=DAY)
    assert pl['totals']['revenue']=='0.00'
    period=AccountingPeriod.objects.get(entity=e)
    change_period_status(period=period,status='locked')
    client=APIClient()
    u=get_user_model().objects.create_user(username='plain',password='review')
    client.force_authenticate(user=u)
    response=client.patch(f'/api/v1/periods/{period.pk}/',{'start_date':'2027-01-01'},format='json')
    assert response.status_code==200
    print('OBS posted revenue can be reclassified; locked period dates can be PATCHed')

def test_config_types_and_vocabulary(setup,tmp_path,monkeypatch):
    path=tmp_path/'clients.yml'
    path.write_text('api_clients:\n  - client_id: review\n    enabled: "false"\n    secret_env: REVIEW_SECRET\n    scopes: [unknown_scope]\n    allowed_event_types: [unknown.event]\n    secret: plaintext_should_be_rejected\n')
    monkeypatch.setenv('REVIEW_SECRET','disposable')
    result=load_api_client_configs(path)
    assert result['review'].enabled is True
    print('OBS config accepts unknown scope/event and plaintext secret field; quoted false enables client')

def test_nonce_reused_on_identical_replay(setup):
    from datetime import datetime, timezone
    p=dict(source_system='source',domain_event_type='note',external_id='one',source_object_type='note',source_object_id='one',occurred_at=datetime(2026,5,1,tzinfo=timezone.utc),payload={})
    first=submit_sync_event(client_id='review',idempotency_key='one',nonce='same',payload=p)
    second=submit_sync_event(client_id='review',idempotency_key='one',nonce='same',payload=p)
    assert first==second
    print('OBS identical idempotent replay accepts reused nonce')
