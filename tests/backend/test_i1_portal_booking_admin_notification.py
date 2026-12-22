"""I-1: one deduplicated admin notification for a visit booking from a signed-in client.

Covers the intake routing (portal client only; public intake and staff/admin/on-behalf
paths unchanged), payloads without pet IDs (W1 flags stay off), duplicate suppression via
the B1A per-recipient send claim, and failure isolation (a notification problem never fails
the saved booking). Real handler + notification service with moto; the email provider
client is mocked, so nothing is sent.
"""
import json
import os
import sys
from unittest.mock import MagicMock, patch

import boto3
import pytest
from moto import mock_aws

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'backend'))

import handlers.intake_handler as ih  # noqa: E402
from common.notifications import service as svc  # noqa: E402
from common.notifications.templates import NotificationTemplates  # noqa: E402

ADMIN = 'admin.i1@example.test'
TENANT = 'tenant-i1'


def _portal_event(body, path='/client/requests'):
    return {'path': path, 'httpMethod': 'POST', 'body': json.dumps(body)}


def _booking(**extra):
    body = {'client_name': 'Client A', 'client_email': 'a@example.test', 'start_date': '2030-07-01',
            'pets': [{'name': 'Buster'}]}
    body.update(extra)
    return body


@pytest.fixture
def portal(monkeypatch):
    """Approved signed-in client on the portal path; intake persistence stubbed."""
    import common.auth as auth
    import common.entitlement as ent
    monkeypatch.setattr(ih, 'require_active_tenant', lambda e: None, raising=False)
    role = {'value': 'client'}
    monkeypatch.setattr(auth, 'get_effective_role', lambda e: role['value'])
    monkeypatch.setattr(auth, 'resolve_client_identity', lambda e: 'client-A')
    monkeypatch.setattr(auth, 'get_current_company_id', lambda e, claims=None: TENANT)
    monkeypatch.setattr(auth, 'resolve_public_intake_tenant', lambda e: TENANT)
    monkeypatch.setattr(auth, 'get_claims', lambda e: {'email': 'a@example.test', 'email_verified': True})
    monkeypatch.setattr(ih, 'get_item', lambda pk, sk: {'is_active': True, 'portal_enabled': True})
    monkeypatch.setattr(ent, 'check_limit', lambda *a, **k: None, raising=False)
    monkeypatch.setattr(ent, 'get_monthly_bookings_count', lambda c: 0, raising=False)
    monkeypatch.setattr(ent, 'get_active_client_count', lambda c: 0, raising=False)
    monkeypatch.setattr(ent, 'increment_monthly_bookings', lambda c: None, raising=False)
    saved = []
    monkeypatch.setattr(ih, 'put_item', lambda item: saved.append(item) or True)
    monkeypatch.setattr(ih, 'sfn', MagicMock())
    monkeypatch.setattr(ih, 'table', MagicMock(query=MagicMock(return_value={'Items': []})))
    notify = MagicMock(return_value={'success': True, 'message': 'ok'})
    monkeypatch.setattr(ih, 'notify_event', notify)
    yield type('Portal', (), {'saved': saved, 'notify': notify, 'role': role})


def _events(notify):
    return [c.args[0] for c in notify.call_args_list]


# --- intake routing ------------------------------------------------------------------------------

def test_signed_in_client_portal_booking_sends_one_admin_notice(portal):
    res = ih.handler(_portal_event(_booking()), None)
    assert res['statusCode'] == 200
    assert _events(portal.notify) == ['BOOKING_REQUESTED']
    item = portal.notify.call_args.args[1]
    assert item['workflow_type'] == 'VISIT_BOOKING' and item['request_id'] == portal.saved[0]['request_id']


def test_portal_booking_without_pet_ids_keeps_w1_off(portal):
    res = ih.handler(_portal_event(_booking()), None)
    assert res['statusCode'] == 200
    assert portal.saved[0]['pet_ids'] is None            # no pet IDs sent or stored
    assert _events(portal.notify) == ['BOOKING_REQUESTED']


def test_public_intake_still_sends_only_request_received(portal, monkeypatch):
    body = _booking(accepted_terms=True, accepted_privacy=True, terms_version='1', privacy_version='1')
    res = ih.handler(_portal_event(body, path='/requests'), None)
    assert res['statusCode'] == 200
    assert _events(portal.notify) == ['REQUEST_RECEIVED']


@pytest.mark.parametrize('role', ['admin', 'owner', 'staff'])
def test_staff_or_admin_portal_submission_sends_no_booking_notice(portal, role):
    portal.role['value'] = role
    res = ih.handler(_portal_event(_booking()), None)
    assert res['statusCode'] == 200
    assert _events(portal.notify) == []


def test_admin_on_behalf_booking_path_is_unchanged(portal, monkeypatch):
    called = MagicMock(return_value={'statusCode': 200, 'body': '{}'})
    monkeypatch.setattr(ih, '_handle_admin_created_booking', called)
    ih.handler(_portal_event(_booking(source='admin_created')), None)
    called.assert_called_once()
    assert _events(portal.notify) == []


def test_notification_failure_never_fails_the_saved_booking(portal):
    portal.notify.side_effect = RuntimeError('provider down')
    res = ih.handler(_portal_event(_booking()), None)
    assert res['statusCode'] == 200
    assert len(portal.saved) == 1


def test_failed_save_sends_no_notice(portal, monkeypatch):
    monkeypatch.setattr(ih, 'put_item', lambda item: False)
    res = ih.handler(_portal_event(_booking()), None)
    assert res['statusCode'] == 500
    assert _events(portal.notify) == []


# --- notification service: admin-only, one per request (send claim) -----------------------------

@pytest.fixture
def service_env(monkeypatch):
    monkeypatch.setenv('TENANT_RESOLUTION_MODE', 'multi')
    with mock_aws():
        table = boto3.resource('dynamodb', region_name='us-east-1').create_table(
            TableName='i1', KeySchema=[{'AttributeName': 'PK', 'KeyType': 'HASH'},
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
        ledger = []
        with patch('common.db.table', table), \
                patch.object(svc, 'get_notification_client', return_value=client), \
                patch.object(svc, '_write_ledger_entry', side_effect=lambda **kw: ledger.append(kw)), \
                patch.object(svc.NotificationConfig, 'ADMIN_EMAIL', ADMIN), \
                patch.object(svc.NotificationConfig, 'ENABLED', True), \
                patch.object(svc.NotificationConfig, 'DRY_RUN', False):
            yield type('Svc', (), {'table': table, 'client': client, 'ledger': ledger})


def _record(**extra):
    r = {'PK': 'REQ#req-i1', 'SK': 'CLIENT#client-A', 'request_id': 'req-i1', 'client_id': 'client-A',
         'company_id': TENANT, 'client_name': 'Client A', 'client_email': 'a@example.test',
         'service_type': 'WALK_20MIN', 'start_date': '2030-07-01', 'status': 'PENDING_REVIEW',
         'workflow_type': 'VISIT_BOOKING', 'pet_names': 'Buster'}
    r.update(extra)
    return r


def test_booking_notice_goes_only_to_the_admin(service_env):
    res = svc.notify_event('BOOKING_REQUESTED', _record())
    assert res.get('success') is True
    sent_to = [c.kwargs['recipients'] for c in service_env.client.send_email.call_args_list]
    assert sent_to == [[ADMIN]]                      # never the client, never staff
    assert 'a@example.test' not in json.dumps(sent_to)


def test_duplicate_booking_notice_is_suppressed_by_the_send_claim(service_env):
    svc.notify_event('BOOKING_REQUESTED', _record())
    svc.notify_event('BOOKING_REQUESTED', _record())
    assert service_env.client.send_email.call_count == 1
    assert any(e.get('status') == 'skipped_duplicate' for e in service_env.ledger)
    claims = service_env.table.scan()['Items']
    assert [c['claim_status'] for c in claims if c.get('entity_type') == 'NOTIFICATION_CLAIM'] == ['sent']
    assert all(c['cycle_key'] == 'booking:req-i1' for c in claims if c.get('entity_type') == 'NOTIFICATION_CLAIM')


def test_a_different_booking_gets_its_own_notice(service_env):
    svc.notify_event('BOOKING_REQUESTED', _record())
    svc.notify_event('BOOKING_REQUESTED', _record(request_id='req-i1-b', PK='REQ#req-i1-b'))
    assert service_env.client.send_email.call_count == 2


def test_provider_failure_releases_the_claim_so_a_retry_can_send(service_env):
    service_env.client.send_email.side_effect = [
        {'delivered': False, 'mode': 'external_provider', 'provider': 'postmark', 'message_id': None,
         'message': 'provider error'},
        {'delivered': True, 'mode': 'external_provider', 'provider': 'postmark', 'message_id': 'msg-ok',
         'message': 'sent'},
    ]
    first = svc.notify_event('BOOKING_REQUESTED', _record())
    assert first.get('success') is not True
    svc.notify_event('BOOKING_REQUESTED', _record())
    assert service_env.client.send_email.call_count == 2


def test_disabled_preference_sends_nothing(service_env):
    with patch.object(svc.NotificationConfig, 'NOTIFY_ADMIN_ON_BOOKING_REQUESTED', False):
        svc.notify_event('BOOKING_REQUESTED', _record())
    service_env.client.send_email.assert_not_called()


def test_claims_are_tenant_scoped_and_existing_event_cycles_are_unchanged():
    a = svc._claim_keys('tenant-a', 'req-1', 'BOOKING_REQUESTED', 'booking:req-1', ADMIN)
    b = svc._claim_keys('tenant-b', 'req-1', 'BOOKING_REQUESTED', 'booking:req-1', ADMIN)
    assert a != b and a[0].startswith('NOTIFCLAIM#tenant-a#')
    rec = _record(cancellation_request_id='cyc-1')
    assert svc._notification_cycle_key('BOOKING_REQUESTED', rec) == 'booking:req-i1'
    assert svc._notification_cycle_key('VISIT_CANCELLED', rec) == 'cancellation:cyc-1'
    for other in ('REQUEST_RECEIVED', 'CUSTOMER_APPROVED', 'STAFF_ASSIGNED', 'VISIT_SCHEDULED'):
        assert svc._notification_cycle_key(other, rec) is None


def test_existing_event_recipients_are_unchanged(service_env):
    from common.notifications.resolver import resolve_notification_recipients
    cfg = svc.NotificationConfig()
    assert resolve_notification_recipients('REQUEST_RECEIVED', _record(), None, cfg) == [ADMIN]
    assert resolve_notification_recipients('CUSTOMER_APPROVED', _record(), None, cfg) == ['a@example.test']
    assert resolve_notification_recipients('BOOKING_REQUESTED', _record(), None, cfg) == [ADMIN]


# --- template --------------------------------------------------------------------------------

def test_booking_template_is_admin_oriented_and_request_received_is_unchanged():
    ctx = {'client_name': 'Client A', 'pet_names': 'Buster', 'service_type': 'WALK_20MIN',
           'start_date': '2030-07-01', 'request_id': 'req-i1'}
    subject, text, html = NotificationTemplates.get_template('BOOKING_REQUESTED', ctx)
    assert subject.startswith('New Booking Request: Client A')
    assert 'NEW VISIT BOOKING REQUEST' in text and 'client portal' in html
    s2, t2, h2 = NotificationTemplates.get_template('REQUEST_RECEIVED', ctx)
    assert s2.startswith('New Request: Client A') and t2.startswith('NEW REQUEST RECEIVED')
    assert 'A new service request has been submitted and is awaiting review.' in h2
