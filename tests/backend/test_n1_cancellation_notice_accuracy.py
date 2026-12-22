"""N1: accurate, recipient-specific cancellation notices and catalog service labels.

- Labels come from the shared service catalog (WALK_20MIN, CHECK_IN included).
- Each recipient role (customer, assigned staff, admin) gets its own wording; no recipient sees
  another recipient's address, the customer's reason (staff) or admin-only detail.
- A notice lists only the visits cancelled by the current operation: never completed visits,
  never visits cancelled in another cycle; partial and full cancellations are distinguished;
  unknown -> no dates, neutral wording. Covers request approval, direct (bulk and review),
  single-visit bulk and review legacy cancellation, plus #112 recovery.
Real handlers and transitions on moto where it matters; the email provider is mocked.
"""
import json
import os
import sys
from unittest.mock import MagicMock, patch

import boto3
import pytest
from moto import mock_aws

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'backend'))
sys.path.insert(0, os.path.dirname(__file__))

from common.notifications import cancellation_summary as cs  # noqa: E402
from common.notifications import service as svc  # noqa: E402
from common.notifications.templates import NotificationTemplates as T  # noqa: E402


def render(audience=None, summary=None, **ctx):
    base = {'client_name': 'Pat Client', 'pet_names': 'Rex', 'service_type': 'WALK_20MIN',
            'start_date': '2030-01-01', 'end_date': '2030-01-03',
            'selected_dates': ['2030-01-01', '2030-01-02', '2030-01-03'],
            'worker_name': 'Sam Sitter', 'cancellation_reason': 'Family trip moved.'}
    base.update(ctx)
    if audience:
        base['audience'] = audience
    if summary is not None:
        base['cancellation_summary'] = summary
    return T.get_template('VISIT_CANCELLED', base)


# --- A. catalog labels -------------------------------------------------------------------------

@pytest.mark.parametrize('stype, label', [('WALK_20MIN', '20-Minute Walk'), ('CHECK_IN', '30-Minute Check-In'),
                                          ('WALK_30MIN', '30-Minute Walk'), ('OVERNIGHT', 'Overnight Care'),
                                          ('MEET_GREET', 'Meet & Greet')])
def test_service_labels_come_from_the_shared_catalog(stype, label):
    assert T.normalize_context({'service_type': stype})['service_label'] == label
    subject, text, _ = T.get_template('CUSTOMER_APPROVED', {'service_type': stype, 'client_name': 'Pat'})
    assert label in text and 'Walk 20Min' not in text and 'Check In' not in text


def test_unknown_service_type_keeps_the_readable_fallback():
    assert T.normalize_context({'service_type': 'HOUSE_SITTING'})['service_label'] == 'House Sitting'


# --- A. recipient-specific wording --------------------------------------------------------------

FULL = {'scope': 'FULL', 'source': 'REQUEST', 'cancelled_dates': ['2030-01-02', '2030-01-03'], 'completed_count': 0}


def test_customer_staff_and_admin_wording_differ_and_stay_private():
    c_subj, c_text, c_html = render('client', FULL)
    s_subj, s_text, s_html = render('staff', FULL)
    a_subj, a_text, a_html = render('admin', FULL)
    assert c_subj.startswith('Your 20-Minute Walk Visit Has Been Cancelled')
    assert s_subj.startswith('Visit Cancelled: 20-Minute Walk for Rex')
    assert a_subj == 'Booking Cancelled: Pat Client — 20-Minute Walk'
    # Customer: own reason, sitter first name only, no "Client:" row about themselves.
    assert 'Family trip moved.' in c_text and 'Sam' in c_text and 'Sam Sitter' not in c_text + c_html
    assert '- Client:' not in c_text
    # Staff: no customer reason, no sitter row, a staff-oriented lead.
    assert 'Family trip moved.' not in s_text + s_html and 'Assigned Sitter' not in s_text
    assert 'A visit assigned to you was cancelled.' in s_text
    # Admin: full detail.
    assert 'Family trip moved.' in a_text and 'Sam Sitter' in a_text and '- Client: Pat Client' in a_text
    for text in (c_text, c_html, s_text, s_html, a_text, a_html):
        assert '@' not in text


def test_reason_of_an_earlier_request_never_appears_on_a_direct_cancellation():
    direct = dict(FULL, source='DIRECT')
    for audience in ('client', 'admin'):
        _, text, html = render(audience, direct)
        assert 'Family trip moved.' not in text + html


# --- B. which dates are listed -----------------------------------------------------------------

def test_full_partial_visit_and_unknown_wording():
    _, full, _ = render('client', FULL)
    assert 'This 20-Minute Walk booking has been cancelled.' in full
    assert '- Cancelled visits: Jan 2–Jan 3, 2030' in full and 'Jan 1' not in full
    part = {'scope': 'PARTIAL', 'source': 'REQUEST', 'cancelled_dates': ['2030-01-03'], 'completed_count': 2}
    p_subj, p_text, _ = render('client', part)
    assert p_subj.startswith('Some of Your 20-Minute Walk Visits Have Been Cancelled')
    assert 'Visits already completed are not affected.' in p_text
    assert '- Cancelled visit: Jan 3, 2030' in p_text and 'Jan 1' not in p_text and 'Jan 2' not in p_text
    _, admin_part, _ = render('admin', part)
    assert '- Completed visits kept: 2' in admin_part
    _, visit, _ = render('client', {'scope': 'VISIT', 'source': 'VISIT', 'cancelled_dates': ['2030-01-02'],
                                    'completed_count': 0})
    assert 'Other visits on this booking are not affected.' in visit and '- Cancelled visit: Jan 2, 2030' in visit
    for audience in ('client', 'staff', 'admin'):
        _, unk, unk_html = render(audience, cs.unknown('DIRECT'))
        assert 'Any visits already completed are not affected.' in unk
        assert 'Jan' not in unk and 'Jan' not in unk_html and 'Date' not in unk


def test_summary_from_a_transition_plan_lists_only_this_cancellation():
    plan = {'kind': 'CANCEL', 'parent': {}, 'foreign': [],
            'jobs': {'a': {'occurrence_date': '2030-01-01', 'status': 'COMPLETED'},
                     'b': {'occurrence_date': '2030-01-02', 'status': 'ASSIGNED'},
                     'c': {'occurrence_date': '2030-01-03', 'status': 'CANCELLED'}},
            'updates': ['b'], 'preserved': ['a'], 'unchanged': ['c']}
    assert cs.from_transition_plan(plan) == {'scope': 'PARTIAL', 'source': 'DIRECT',
                                             'cancelled_dates': ['2030-01-02'], 'completed_count': 1}
    plan.update(updates=['b', 'c'], preserved=[], unchanged=[])
    assert cs.from_transition_plan(plan)['scope'] == 'FULL'
    plan['jobs']['b'] = {'status': 'ASSIGNED'}                       # undated visit
    assert cs.from_transition_plan(plan)['scope'] == 'UNKNOWN'
    assert cs.from_transition_plan(None)['scope'] == 'UNKNOWN'
    assert cs.from_transition_plan(dict(plan, kind='RESET'))['scope'] == 'UNKNOWN'


def test_summary_from_snapshots_excludes_completed_and_earlier_cancellations():
    before = {'a': {'status': 'COMPLETED', 'occurrence_date': '2030-01-01', 'completed_at': 'x'},
              'b': {'status': 'ASSIGNED', 'occurrence_date': '2030-01-02'},
              'c': {'status': 'CANCELLED', 'occurrence_date': '2030-01-03'}}
    after = dict(before, b={'status': 'CANCELLED', 'occurrence_date': '2030-01-02'})
    assert cs.from_visit_snapshots({}, before, after) == {
        'scope': 'PARTIAL', 'source': 'REQUEST', 'cancelled_dates': ['2030-01-02'], 'completed_count': 1}
    assert cs.from_visit_snapshots({}, before, dict(after, b=None))['scope'] == 'UNKNOWN'           # unreadable
    assert cs.from_visit_snapshots({}, before, dict(after, b={'status': 'ASSIGNED'}))['scope'] == 'UNKNOWN'
    assert cs.from_visit_snapshots({}, None, after)['scope'] == 'UNKNOWN'                          # bad links
    only_old = {'c': before['c']}
    assert cs.from_visit_snapshots({}, only_old, only_old)['scope'] == 'UNKNOWN'                   # nothing new


@pytest.mark.parametrize('parent, scope, dates', [
    ({'start_date': '2030-01-05'}, 'FULL', ['2030-01-05']),
    ({'selected_dates': ['2030-01-06', '2030-01-05']}, 'FULL', ['2030-01-05', '2030-01-06']),
    ({'start_date': '2030-01-05', 'completed_count': 1}, 'UNKNOWN', []),
    ({'start_date': '2030-01-05', 'end_date': '2030-01-07'}, 'UNKNOWN', []),    # range without visits
    ({'selected_dates': ['2030-01-05', 'soon']}, 'UNKNOWN', []),
])
def test_parent_only_bookings(parent, scope, dates):
    s = cs.from_visit_snapshots(parent, {}, {})
    assert s['scope'] == scope and s['cancelled_dates'] == dates


def test_single_visit_summary():
    job = {'PK': 'JOB#v', 'occurrence_date': '2030-01-02', 'status': 'CANCELLED'}
    assert cs.for_single_visit(job, 'ASSIGNED') == {'scope': 'VISIT', 'source': 'VISIT',
                                                    'cancelled_dates': ['2030-01-02'], 'completed_count': 0}
    assert cs.for_single_visit(job, 'CANCELLED')['scope'] == 'UNKNOWN'          # already cancelled
    assert cs.for_single_visit(job, 'COMPLETED')['scope'] == 'UNKNOWN'


# --- A. per-recipient dispatch (real service, mocked provider) ----------------------------------

ADMIN = 'admin.n1@example.test'
CLIENT_EMAIL = 'client.n1@example.test'
STAFF_EMAIL = 'staff.n1@example.test'


@pytest.fixture
def service_env(monkeypatch):
    monkeypatch.setenv('TENANT_RESOLUTION_MODE', 'multi')
    with mock_aws():
        table = boto3.resource('dynamodb', region_name='us-east-1').create_table(
            TableName='n1', KeySchema=[{'AttributeName': 'PK', 'KeyType': 'HASH'},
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
            yield client


def _record(**extra):
    r = {'PK': 'REQ#req-n1', 'SK': 'CLIENT#client-n1', 'request_id': 'req-n1', 'client_id': 'client-n1',
         'company_id': 'tog_and_dogs', 'client_name': 'Pat Client', 'client_email': CLIENT_EMAIL,
         'worker_id': STAFF_EMAIL, 'worker_name': 'Sam Sitter', 'service_type': 'CHECK_IN',
         'start_date': '2030-01-01', 'end_date': '2030-01-03',
         'selected_dates': ['2030-01-01', '2030-01-02', '2030-01-03'], 'status': 'CANCELLED',
         'cancellation_request_id': 'cyc-1', 'cancellation_reason': 'Family trip moved.',
         'cancellation_summary': {'scope': 'PARTIAL', 'source': 'REQUEST', 'cancelled_dates': ['2030-01-03'],
                                  'completed_count': 2}}
    r.update(extra)
    return r


def _sent(client):
    return {c.kwargs['recipients'][0]: c.kwargs for c in client.send_email.call_args_list}


def test_each_recipient_gets_its_own_wording_and_only_its_own_address(service_env):
    res = svc.notify_event('VISIT_CANCELLED', _record())
    assert res['success'] is True
    sent = _sent(service_env)
    assert set(sent) == {CLIENT_EMAIL, STAFF_EMAIL, ADMIN}
    assert sent[CLIENT_EMAIL]['subject'].startswith('Some of Your 30-Minute Check-In Visits Have Been Cancelled')
    assert sent[STAFF_EMAIL]['subject'].startswith('Visit Cancelled: 30-Minute Check-In')
    assert sent[ADMIN]['subject'] == 'Booking Cancelled: Pat Client — 30-Minute Check-In'
    for rcpt, msg in sent.items():
        blob = msg['body_text'] + msg['body_html'] + msg['subject']
        assert 'Jan 1' not in blob and 'Jan 2' not in blob and 'Jan 3, 2030' in blob   # only this cancellation
        for other in {CLIENT_EMAIL, STAFF_EMAIL, ADMIN} - {rcpt}:
            assert other not in blob
    assert 'Family trip moved.' not in sent[STAFF_EMAIL]['body_text'] + sent[STAFF_EMAIL]['body_html']


def test_dedup_claims_still_hold_per_recipient(service_env):
    svc.notify_event('VISIT_CANCELLED', _record())
    svc.notify_event('VISIT_CANCELLED', _record())
    assert service_env.send_email.call_count == 3                     # second run: all skipped


def test_a_record_without_a_summary_never_lists_booking_dates(service_env):
    rec = _record()
    rec.pop('cancellation_summary')
    svc.notify_event('VISIT_CANCELLED', rec)
    for msg in _sent(service_env).values():
        assert 'Jan' not in msg['body_text'] and 'Any visits already completed are not affected.' in msg['body_text']


def test_admin_who_is_also_the_customer_gets_the_customer_wording(service_env):
    with patch.object(svc.NotificationConfig, 'ADMIN_EMAIL', CLIENT_EMAIL):
        svc.notify_event('VISIT_CANCELLED', _record())
    sent = _sent(service_env)
    assert sent[CLIENT_EMAIL]['subject'].startswith('Some of Your')
    assert service_env.send_email.call_count == 2


# --- B. request approval end to end (cancellation handler, real cascade on moto) ---------------

from test_cancellation_decision_safety import env, decide  # noqa: E402,F401


def _seed_request(env, key, jobs):
    env.seed(key, status='CANCELLATION_REQUESTED', prior='ASSIGNED',
             jobs=[(j, s, 'w1') for j, s, *_ in jobs])
    for j, s, d, *rest in jobs:
        job = env.job(j, key)
        job.update({'occurrence_date': d, **(rest[0] if rest else {})})
        env.table.put_item(Item=job)
    env.notify.reset_mock()


def _request_summary(env):
    calls = [c for c in env.notify.call_args_list if c.args and c.args[0] == 'VISIT_CANCELLED']
    assert len(calls) == 1
    return calls[0].args[1]['cancellation_summary']


def test_request_approval_lists_only_the_visits_it_cancelled(env):
    _seed_request(env, 'N1', [('a', 'COMPLETED', '2030-01-01', {'completed_at': '2030-01-01T16:00:00+00:00'}),
                              ('b', 'ASSIGNED', '2030-01-02'),
                              ('c', 'CANCELLED', '2030-01-03'),
                              ('d', 'ASSIGNED', '2030-01-04')])
    assert decide('N1', 'APPROVE')['statusCode'] == 200
    assert _request_summary(env) == {'scope': 'PARTIAL', 'source': 'REQUEST',
                                     'cancelled_dates': ['2030-01-02', '2030-01-04'], 'completed_count': 1}
    assert env.job('a', 'N1')['status'] == 'COMPLETED'                 # history preserved


def test_request_approval_of_untouched_booking_is_full(env):
    _seed_request(env, 'N2', [('a', 'ASSIGNED', '2030-01-01'), ('b', 'ASSIGNED', '2030-01-02')])
    assert decide('N2', 'APPROVE')['statusCode'] == 200
    assert _request_summary(env)['scope'] == 'FULL'
    assert _request_summary(env)['cancelled_dates'] == ['2030-01-01', '2030-01-02']


def test_request_approval_with_a_failed_cascade_uses_neutral_wording(env):
    _seed_request(env, 'N3', [('a', 'ASSIGNED', '2030-01-01')])
    with patch('common.cascade.cascade_status_to_job', return_value={'success': False, 'failed_count': 1,
                                                                      'message': 'boom'}):
        assert decide('N3', 'APPROVE')['statusCode'] == 200
    assert _request_summary(env)['scope'] == 'UNKNOWN'


def test_denial_sends_no_customer_email(env):
    _seed_request(env, 'N4', [('a', 'ASSIGNED', '2030-01-01')])
    assert decide('N4', 'DENY')['statusCode'] == 200
    assert [c for c in env.notify.call_args_list if c.args and c.args[0] == 'VISIT_CANCELLED'] == []
