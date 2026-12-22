"""N-C: QUOTE_SENT customer notification.

Product decisions under test:
- goes to the booking's intended customer only;
- sent only after the quote send is persisted; a draft save sends nothing;
- a successful notice for a quote revision is not duplicated by a repeat send;
- a new revision gets a new notice;
- a failed attempt stays retryable;
- dedup accounts for tenant, booking, revision and recipient;
- a notification failure never invalidates the saved quote;
- no payment link / Stripe content.
Handler wiring uses the fake table of test_quote_contract_handlers; the notification service
runs for real on moto with the email provider mocked (nothing is sent).
"""
import json
import os
import sys
from decimal import Decimal
from unittest.mock import MagicMock, patch

import boto3
import pytest
from moto import mock_aws

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'backend'))
sys.path.insert(0, os.path.dirname(__file__))

import handlers.admin_handler as ah  # noqa: E402
from common.notifications import service as svc  # noqa: E402
from common.notifications.templates import NotificationTemplates  # noqa: E402
from test_quote_contract_handlers import (  # noqa: E402,F401
    FakeTable, make_event, make_request_record, patched_auth)


def _send(monkeypatch, req, table=None, notify=None):
    table = table or FakeTable()
    monkeypatch.setattr(ah, 'get_item', MagicMock(return_value=req))
    notify = notify or MagicMock(return_value={'success': True, 'message': 'Email sent.'})
    monkeypatch.setattr(ah, 'notify_event', notify)
    event = make_event('POST', '/admin/requests/req-001/quote/send', body={},
                       path_params={'requestId': 'req-001'}, query_params={'clientId': 'client-001'})
    orig = ah.table
    try:
        ah.table = table
        resp = ah.handler(event, None)
    finally:
        ah.table = orig
    return resp, table, notify


# --- handler wiring --------------------------------------------------------------------------

def test_notice_is_sent_once_after_the_send_is_persisted(patched_auth, monkeypatch):
    order = []
    table = FakeTable()
    real_update = table.update_item
    table.update_item = lambda **kw: order.append('persist') or real_update(**kw)
    notify = MagicMock(side_effect=lambda *a, **k: order.append('notify') or {'success': True, 'message': 'Email sent.'})
    req = make_request_record(quote_status='DRAFT', quote_amount_cents=5000, quote_revision=1)
    resp, _, _ = _send(monkeypatch, req, table, notify)
    assert resp['statusCode'] == 200
    assert order == ['persist', 'notify']
    event_type, record = notify.call_args.args
    assert event_type == 'QUOTE_SENT'
    assert record['quote_status'] == 'SENT' and record['quote_revision'] == 1
    assert record['client_email'] == 'jane@example.com' and record['request_id'] == 'req-001'
    assert json.loads(resp['body'])['notification_status'] == 'SENT'


def test_conflict_or_rejected_send_sends_nothing(patched_auth, monkeypatch):
    req = make_request_record(quote_status='DRAFT', quote_amount_cents=5000, quote_revision=1)
    resp, _, notify = _send(monkeypatch, req, FakeTable(raise_conditional=True))
    assert resp['statusCode'] == 409 and notify.call_count == 0
    zero = make_request_record(quote_status='DRAFT', quote_amount_cents=0, quote_revision=1)
    resp, _, notify = _send(monkeypatch, zero)
    assert resp['statusCode'] == 400 and notify.call_count == 0


def test_draft_save_sends_nothing(patched_auth, monkeypatch):
    notify = MagicMock()
    monkeypatch.setattr(ah, 'notify_event', notify)
    monkeypatch.setattr(ah, 'get_item', MagicMock(return_value=make_request_record()))
    event = make_event('PATCH', '/admin/requests/req-001/quote', body={'quote_amount_cents': 5000},
                       path_params={'requestId': 'req-001'}, query_params={'clientId': 'client-001'})
    orig = ah.table
    try:
        ah.table = FakeTable()
        resp = ah.handler(event, None)
    finally:
        ah.table = orig
    assert resp['statusCode'] == 200 and notify.call_count == 0


@pytest.mark.parametrize('outcome', ['raise', 'fail'])
def test_notification_failure_never_invalidates_the_saved_quote(patched_auth, monkeypatch, outcome):
    notify = (MagicMock(side_effect=RuntimeError('provider down')) if outcome == 'raise'
              else MagicMock(return_value={'success': False, 'message': 'Notification failed.'}))
    req = make_request_record(quote_status='DRAFT', quote_amount_cents=5000, quote_revision=1)
    resp, table, _ = _send(monkeypatch, req, notify=notify)
    body = json.loads(resp['body'])
    assert resp['statusCode'] == 200 and body['quote_status'] == 'SENT'
    assert body['notification_status'] == 'NOT_SENT'
    assert len(table.update_calls) == 1                      # the quote write stands, nothing undone


def test_repeat_send_reports_already_sent(patched_auth, monkeypatch):
    req = make_request_record(quote_status='SENT', quote_amount_cents=5000, quote_revision=2)
    notify = MagicMock(return_value={'success': True, 'message': 'Skipped: duplicate notification already sent.'})
    resp, _, _ = _send(monkeypatch, req, notify=notify)
    assert json.loads(resp['body'])['notification_status'] == 'ALREADY_SENT'


# --- notification service (real, moto) --------------------------------------------------------

CUSTOMER = 'jane@example.com'
ADMIN = 'admin.n2@example.test'


@pytest.fixture
def service_env(monkeypatch):
    monkeypatch.setenv('TENANT_RESOLUTION_MODE', 'multi')
    with mock_aws():
        table = boto3.resource('dynamodb', region_name='us-east-1').create_table(
            TableName='n2', KeySchema=[{'AttributeName': 'PK', 'KeyType': 'HASH'},
                                       {'AttributeName': 'SK', 'KeyType': 'RANGE'}],
            AttributeDefinitions=[{'AttributeName': k, 'AttributeType': 'S'} for k in ('PK', 'SK')],
            BillingMode='PAY_PER_REQUEST')
        client = MagicMock()
        counter = {'n': 0}

        def send_email(recipients, **kw):
            counter['n'] += 1
            return {'delivered': True, 'mode': 'external_provider', 'provider': 'postmark',
                    'message_id': f"msg-{counter['n']}", 'message': 'sent'}
        client.send_email.side_effect = send_email
        with patch('common.db.table', table), \
                patch.object(svc, 'get_notification_client', return_value=client), \
                patch.object(svc, '_write_ledger_entry'), \
                patch.object(svc.NotificationConfig, 'ADMIN_EMAIL', ADMIN), \
                patch.object(svc.NotificationConfig, 'ENABLED', True), \
                patch.object(svc.NotificationConfig, 'DRY_RUN', False):
            yield type('Svc', (), {'table': table, 'client': client})


def _rec(**extra):
    r = make_request_record(quote_status='SENT', quote_revision=1, quote_amount_cents=Decimal('12345'),
                            service_type='WALK_20MIN', pet_names='Rex', status='QUOTE_SENT',
                            worker_id='staff@example.test', stripe_payment_url='https://pay.example.test/x',
                            quote_notes_internal='internal margin note', admin_notes='internal')
    r.update(extra)
    return r


def _claims(env):
    return [i for i in env.table.scan()['Items'] if i.get('entity_type') == 'NOTIFICATION_CLAIM']


def test_quote_notice_goes_only_to_the_customer_with_no_payment_or_internal_content(service_env):
    res = svc.notify_event('QUOTE_SENT', _rec())
    assert res['success'] is True and res['message'] == 'Email sent.'
    calls = service_env.client.send_email.call_args_list
    assert [c.kwargs['recipients'] for c in calls] == [[CUSTOMER]]       # never staff or admin
    msg = calls[0].kwargs
    blob = msg['subject'] + msg['body_text'] + msg['body_html']
    label = NotificationTemplates.normalize_context({'service_type': 'WALK_20MIN'})['service_label']
    assert msg['subject'] == f'Your {label} Quote Is Ready — Tog & Dogs'   # catalog label once N1 lands
    assert '$123.45' in blob and 'Rex' in blob
    for forbidden in ('pay.example.test', 'Stripe', 'internal', ADMIN, 'staff@example.test'):
        assert forbidden not in blob


def test_repeat_of_the_same_revision_is_not_re_sent(service_env):
    svc.notify_event('QUOTE_SENT', _rec())
    second = svc.notify_event('QUOTE_SENT', _rec())
    assert service_env.client.send_email.call_count == 1
    assert second['success'] is True and second['message'].startswith('Skipped')
    assert [c['cycle_key'] for c in _claims(service_env)] == ['quote:r1']


def test_a_new_revision_gets_a_new_notice(service_env):
    svc.notify_event('QUOTE_SENT', _rec(quote_revision=1))
    svc.notify_event('QUOTE_SENT', _rec(quote_revision=Decimal('2')))
    assert service_env.client.send_email.call_count == 2
    assert sorted(c['cycle_key'] for c in _claims(service_env)) == ['quote:r1', 'quote:r2']


def test_a_failed_attempt_stays_retryable(service_env):
    service_env.client.send_email.side_effect = [
        {'delivered': False, 'mode': 'external_provider', 'provider': 'postmark', 'message_id': None,
         'message': 'provider error'},
        {'delivered': True, 'mode': 'external_provider', 'provider': 'postmark', 'message_id': 'ok',
         'message': 'sent'},
    ]
    first = svc.notify_event('QUOTE_SENT', _rec())
    assert first['success'] is not True
    second = svc.notify_event('QUOTE_SENT', _rec())
    assert second['message'] == 'Email sent.' and service_env.client.send_email.call_count == 2


def test_dedup_is_scoped_by_tenant_booking_revision_and_recipient():
    base = svc._claim_keys('tog_and_dogs', 'req-001', 'QUOTE_SENT', 'quote:r1', CUSTOMER)
    assert base != svc._claim_keys('test_tenant_alpha', 'req-001', 'QUOTE_SENT', 'quote:r1', CUSTOMER)
    assert base != svc._claim_keys('tog_and_dogs', 'req-002', 'QUOTE_SENT', 'quote:r1', CUSTOMER)
    assert base != svc._claim_keys('tog_and_dogs', 'req-001', 'QUOTE_SENT', 'quote:r2', CUSTOMER)
    assert base != svc._claim_keys('tog_and_dogs', 'req-001', 'QUOTE_SENT', 'quote:r1', 'other@example.test')
    assert svc._notification_cycle_key('QUOTE_SENT', {'quote_revision': 3}) == 'quote:r3'
    assert svc._notification_cycle_key('QUOTE_SENT', {}) == 'quote:r1'


def test_a_customer_change_on_the_booking_gets_its_own_notice(service_env):
    svc.notify_event('QUOTE_SENT', _rec())
    svc.notify_event('QUOTE_SENT', _rec(client_email='new.owner@example.test'))
    assert [c.kwargs['recipients'] for c in service_env.client.send_email.call_args_list] == [
        [CUSTOMER], ['new.owner@example.test']]


def test_disabled_preference_or_missing_customer_email_sends_nothing(service_env):
    with patch.object(svc.NotificationConfig, 'NOTIFY_CLIENT_ON_QUOTE_SENT', False):
        svc.notify_event('QUOTE_SENT', _rec())
    svc.notify_event('QUOTE_SENT', _rec(client_email=None))
    service_env.client.send_email.assert_not_called()


@pytest.mark.parametrize('cents, shown', [(Decimal('5000'), '$50.00'), (123456, '$1,234.56'), (None, ''),
                                          (Decimal('12.5'), ''), (-1, ''), (True, '')])
def test_amount_display(cents, shown):
    assert svc._quote_amount_display({'quote_amount_cents': cents}) == shown


def test_template_omits_unknown_amount_and_escapes_html():
    subject, text, html = NotificationTemplates.get_template(
        'QUOTE_SENT', {'client_name': '<b>Jane</b>', 'pet_names': 'Rex', 'service_type': 'CHECK_IN'})
    assert 'Quoted Price' not in text and '<b>Jane</b>' not in html and '&lt;b&gt;Jane&lt;/b&gt;' in html
    assert 'Check In' in subject or 'Check-In' in subject
