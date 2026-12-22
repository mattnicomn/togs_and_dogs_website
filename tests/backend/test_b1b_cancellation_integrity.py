"""B1B: cancellation and calendar integrity.

Staff SMS default-off, sanitized follow-up failures (responses, stored sync_failures,
internal errors, legacy records served by the booking APIs), truthful notification
results, completed-visit calendar preservation, updated_at and the approval audit.
Reuses the moto fixture of test_cancellation_decision_safety (real conditional writes).
"""
import json
import os
import pathlib
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'backend'))
sys.path.insert(0, os.path.dirname(__file__))

from handlers import cancellation_handler as ch  # noqa: E402
from test_cancellation_decision_safety import (  # noqa: E402,F401
    env, decide, request_cancel, admin_event, body_of, CLIENT, TENANT, OTHER_TENANT)

RAW_ARN = ("User: arn:aws:sts::358604342897:assumed-role/togs-and-dogs-prod-lambda-exec/fn is not "
           "authorized to perform: SNS:Publish on resource: arn:aws:sns:us-east-1:358604342897:topic")
FORBIDDEN = ("arn:", "358604342897", "User:", "assumed-role", "Traceback", "evt-")
REPO = pathlib.Path(__file__).resolve().parents[2]


def _assert_safe(obj):
    blob = json.dumps(obj, default=str)
    for bad in FORBIDDEN:
        assert bad not in blob, f"{bad!r} leaked: {blob[:300]}"


def _set_job_event(env, job_id, key, event_id, company=None):
    item = env.job(job_id, key)
    item['google_event_id'] = event_id
    if company:
        item['company_id'] = company
    env.table.put_item(Item=item)


def _deleted_ids(env):
    return [c.args[0] for c in env.gcal.call_args_list]


# --- 1. staff SMS ------------------------------------------------------------------------------

def test_staff_sms_disabled_by_default(env, monkeypatch):
    monkeypatch.delenv('STAFF_SMS_ENABLED', raising=False)
    env.seed('s1', status='CANCELLATION_REQUESTED', prior='ASSIGNED', worker_id='w1')
    res = decide('s1', 'APPROVE')
    b = body_of(res)
    assert res['statusCode'] == 200 and b['new_status'] == 'CANCELLED'
    env.sns.assert_not_called()
    assert b['sns_message_id'] is None
    assert not [w for w in b['warnings'] if w['type'] == 'SNS_NOTIFICATION']
    assert env.notify.call_count == 1          # email is independent of SMS


@pytest.mark.parametrize("value", ["false", "0", "", "TRUE-ish", "yes"])
def test_staff_sms_only_enabled_by_exact_true(env, monkeypatch, value):
    monkeypatch.setenv('STAFF_SMS_ENABLED', value)
    env.seed('s2', status='CANCELLATION_REQUESTED', prior='ASSIGNED', worker_id='w1')
    decide('s2', 'APPROVE')
    env.sns.assert_not_called()


def test_staff_sms_enabled_failure_is_sanitized(env, monkeypatch):
    monkeypatch.setenv('STAFF_SMS_ENABLED', 'true')
    env.seed('s3', status='CANCELLATION_REQUESTED', prior='ASSIGNED', worker_id='w1')
    env.sns.side_effect = RuntimeError(RAW_ARN)
    b = body_of(decide('s3', 'APPROVE'))
    assert [w['code'] for w in b['warnings']] == ['SMS_NOTIFICATION_FAILED']
    _assert_safe(b)
    _assert_safe(env.req('s3')['sync_failures'])


# --- 2. sanitized errors ---------------------------------------------------------------------------

def test_all_followup_failures_are_codes_with_fixed_messages(env, monkeypatch):
    from common.followup_failures import FOLLOWUP_FAILURE_MESSAGES
    monkeypatch.setenv('STAFF_SMS_ENABLED', 'true')
    env.seed('e1', status='CANCELLATION_REQUESTED', prior='ASSIGNED', worker_id='w1',
             google_event_id='evt-parent')
    env.gcal.return_value = (False, False, RAW_ARN)
    env.sns.side_effect = RuntimeError(RAW_ARN)
    env.notify.side_effect = RuntimeError(RAW_ARN)
    env.audit.side_effect = RuntimeError(RAW_ARN)
    b = body_of(decide('e1', 'APPROVE'))
    stored = env.req('e1')['sync_failures']
    for entries in (b['warnings'], stored):
        assert sorted(w['type'] for w in entries) == ['AUDIT_LOG', 'GOOGLE_CALENDAR', 'NOTIFICATION', 'SNS_NOTIFICATION']
        for w in entries:
            assert w['error'] == FOLLOWUP_FAILURE_MESSAGES[w['code']]
    _assert_safe(b)
    _assert_safe(stored)
    assert env.req('e1')['google_event_id'] == 'evt-parent'


def test_internal_error_does_not_return_exception_text():
    event = dict(admin_event(), httpMethod='PUT', path='/admin/cancel/decision', body='{}')
    with patch('common.entitlement.require_active_tenant', return_value=None), \
            patch.object(ch, 'handle_admin_decision', side_effect=RuntimeError(RAW_ARN)):
        res = ch.handler(event, None)
    assert res['statusCode'] == 500
    _assert_safe(json.loads(res['body']))


def test_legacy_raw_sync_failures_are_sanitized_by_booking_api_projection():
    from common.auth import sanitize_booking_for_role
    legacy = {'PK': 'REQ#x', 'status': 'CANCELLED', 'sync_failures': [
        {'type': 'SNS_NOTIFICATION', 'error': f'SNS notification failed: {RAW_ARN}', 'timestamp': '2026-12-15T03:30:14+00:00'},
        {'type': 'GOOGLE_CALENDAR', 'error': 'Event ID evt-9 cleanup failed: boom'},
        {'type': '<script>', 'error': 'x'}, 'not-a-dict']}
    original = json.dumps(legacy)
    for role in ('owner', 'admin', 'staff'):
        out = sanitize_booking_for_role(legacy, role)
        _assert_safe(out['sync_failures'])
        assert [f['code'] for f in out['sync_failures']] == [
            'SMS_NOTIFICATION_FAILED', 'CALENDAR_CLEANUP_FAILED', 'FOLLOW_UP_FAILED', 'FOLLOW_UP_FAILED']
        assert out['sync_failures'][0]['timestamp'] == '2026-12-15T03:30:14+00:00'
    assert json.dumps(legacy) == original      # stored record object not modified


def test_web_and_mobile_allowlists_cover_every_backend_code():
    from common.followup_failures import FOLLOWUP_FAILURE_MESSAGES
    web = (REPO / 'web' / 'src' / 'utils' / 'cancellationFollowups.js').read_text(encoding='utf-8')
    mobile = (REPO / 'mobile' / 'src' / 'utils' / 'cancellationFollowups.ts').read_text(encoding='utf-8')
    for code in FOLLOWUP_FAILURE_MESSAGES:
        assert code in web, f"web missing {code}"
        assert code in mobile, f"mobile missing {code}"


# --- 4. notification results -----------------------------------------------------------------------

@pytest.mark.parametrize("result, code", [
    ({'success': False, 'message': 'Email sent to 2 of 3 recipients.'}, 'NOTIFICATION_PARTIAL'),
    ({'success': False, 'message': 'Notification not sent: delivery could not be safely recorded; retry later.'}, 'NOTIFICATION_FAILED'),
    ({'success': True, 'message': 'Email sent.'}, None),
    ({'success': True, 'message': 'Skipped: duplicate notification already sent.'}, None),
])
def test_notification_result_is_reported_without_reversing_cancellation(env, result, code):
    env.seed('n1', status='CANCELLATION_REQUESTED', prior='ASSIGNED')
    env.notify.return_value = result
    res = decide('n1', 'APPROVE')
    b = body_of(res)
    assert res['statusCode'] == 200 and env.req('n1')['status'] == 'CANCELLED'
    codes = [w['code'] for w in b['warnings'] if w['type'] == 'NOTIFICATION']
    assert codes == ([code] if code else [])
    _assert_safe(b)
    # no automatic resend: a replay never calls notify again
    decide('n1', 'APPROVE')
    assert env.notify.call_count == 1


# --- 5. calendar preservation ---------------------------------------------------------------------

def test_completed_visit_event_preserved_open_visit_event_removed(env):
    env.notify.return_value = {'success': True, 'message': 'Email sent.'}
    env.seed('c1', status='CANCELLATION_REQUESTED', prior='ASSIGNED', completed_count=1, jobs=[
        ('j1', 'COMPLETED', 'w1'), ('j2', 'ASSIGNED', 'w1')])
    _set_job_event(env, 'j1', 'c1', 'evt-done')
    _set_job_event(env, 'j2', 'c1', 'evt-open')
    b = body_of(decide('c1', 'APPROVE'))
    assert _deleted_ids(env) == ['evt-open']
    assert env.job('j1', 'c1')['google_event_id'] == 'evt-done'
    assert env.job('j1', 'c1')['status'] == 'COMPLETED'
    assert 'google_event_id' not in env.job('j2', 'c1')
    assert env.job('j2', 'c1')['status'] == 'CANCELLED'
    assert b['warnings'] == []


def test_completed_event_shared_with_parent_is_preserved(env):
    env.seed('c2', status='CANCELLATION_REQUESTED', prior='ASSIGNED', google_event_id='evt-shared',
             completed_count=1, jobs=[('j1', 'COMPLETED', 'w1'), ('j2', 'ASSIGNED', 'w1')])
    _set_job_event(env, 'j1', 'c2', 'evt-shared')
    _set_job_event(env, 'j2', 'c2', 'evt-open')
    decide('c2', 'APPROVE')
    assert _deleted_ids(env) == ['evt-open']
    assert env.req('c2')['google_event_id'] == 'evt-shared'
    assert env.job('j1', 'c2')['google_event_id'] == 'evt-shared'


def test_open_event_shared_by_two_open_visits_deleted_once(env):
    env.seed('c3', status='CANCELLATION_REQUESTED', prior='ASSIGNED', jobs=[
        ('j1', 'ASSIGNED', 'w1'), ('j2', 'ASSIGNED', 'w1')])
    _set_job_event(env, 'j1', 'c3', 'evt-same')
    _set_job_event(env, 'j2', 'c3', 'evt-same')
    decide('c3', 'APPROVE')
    assert _deleted_ids(env) == ['evt-same']
    assert 'google_event_id' not in env.job('j1', 'c3') and 'google_event_id' not in env.job('j2', 'c3')


def test_missing_job_makes_parent_event_ambiguous_and_preserved(env):
    env.seed('c4', status='CANCELLATION_REQUESTED', prior='ASSIGNED', google_event_id='evt-parent',
             jobs=[('j2', 'ASSIGNED', 'w1')])
    item = env.req('c4')
    item['job_ids'] = ['j-missing', 'j2']
    env.table.put_item(Item=item)
    _set_job_event(env, 'j2', 'c4', 'evt-open')
    # B2: a linked visit that cannot be found refuses the APPROVE outright.
    refused = decide('c4', 'APPROVE')
    assert refused['statusCode'] == 409 and body_of(refused)['code'] == ch.CODE_VISIT_STATE_UNKNOWN
    assert _deleted_ids(env) == [] and env.req('c4')['status'] == 'CANCELLATION_REQUESTED'
    # A JOB that disappears after the guard read (guard bypassed): calendar cleanup still
    # treats the missing visit as ambiguous and keeps the parent's event.
    with patch.object(ch, '_visits_in_progress', return_value=[]):
        b = body_of(decide('c4', 'APPROVE'))
    assert _deleted_ids(env) == ['evt-open']
    assert env.req('c4')['google_event_id'] == 'evt-parent'
    codes = {w['code'] for w in b['warnings']}
    assert {'JOB_MISSING', 'CALENDAR_CLEANUP_SKIPPED'} <= codes
    _assert_safe(b)


def test_completed_at_without_status_counts_as_completed(env):
    env.seed('c9', status='CANCELLATION_REQUESTED', prior='ASSIGNED', jobs=[('j1', 'ASSIGNED', 'w1')])
    item = env.job('j1', 'c9')
    item.update(google_event_id='evt-done', completed_at='2026-12-15T03:00:57+00:00')
    env.table.put_item(Item=item)
    decide('c9', 'APPROVE')
    assert _deleted_ids(env) == []
    assert env.job('j1', 'c9')['google_event_id'] == 'evt-done'


def test_unverifiable_job_status_preserves_its_and_parent_event(env):
    env.seed('c10', status='CANCELLATION_REQUESTED', prior='ASSIGNED', google_event_id='evt-parent',
             jobs=[('j1', 'ASSIGNED', 'w1')])
    item = env.job('j1', 'c10')
    item.update(google_event_id='evt-odd', status=7)
    env.table.put_item(Item=item)
    with patch('common.cascade.cascade_status_to_job', return_value={'success': True}):
        b = body_of(decide('c10', 'APPROVE'))
    assert _deleted_ids(env) == []
    assert 'CALENDAR_CLEANUP_SKIPPED' in {w['code'] for w in b['warnings']}


def test_parent_only_booking_with_completion_preserves_event(env):
    env.seed('c5', status='CANCELLATION_REQUESTED', prior='ASSIGNED', google_event_id='evt-parent',
             completed_count=1)
    b = body_of(decide('c5', 'APPROVE'))
    assert _deleted_ids(env) == []
    assert env.req('c5')['google_event_id'] == 'evt-parent'
    assert [w['code'] for w in b['warnings']] == ['CALENDAR_CLEANUP_SKIPPED']


def test_parent_only_booking_without_completion_still_cleaned(env):
    env.seed('c6', status='CANCELLATION_REQUESTED', prior='ASSIGNED', google_event_id='evt-parent')
    decide('c6', 'APPROVE')
    assert _deleted_ids(env) == ['evt-parent']
    assert 'google_event_id' not in env.req('c6')


def test_other_tenant_job_event_never_deleted(env):
    env.seed('c7', status='CANCELLATION_REQUESTED', prior='ASSIGNED', google_event_id='evt-parent',
             jobs=[('j1', 'ASSIGNED', 'w1'), ('j2', 'ASSIGNED', 'w1')])
    _set_job_event(env, 'j1', 'c7', 'evt-foreign', company=OTHER_TENANT)
    _set_job_event(env, 'j2', 'c7', 'evt-open')
    b = body_of(decide('c7', 'APPROVE'))
    assert 'evt-foreign' not in _deleted_ids(env)
    assert env.job('j1', 'c7')['google_event_id'] == 'evt-foreign'
    assert sorted(_deleted_ids(env)) == ['evt-open', 'evt-parent']   # own-tenant events only
    assert 'CALENDAR_TENANT_MISMATCH' in {w['code'] for w in b['warnings']}
    for call in env.gcal.call_args_list:
        assert call.kwargs.get('company_id') == TENANT


def test_reconcile_replay_retries_only_open_event_and_never_completed(env):
    env.notify.return_value = {'success': True, 'message': 'Email sent.'}
    env.seed('c8', status='CANCELLATION_REQUESTED', prior='ASSIGNED', completed_count=1, jobs=[
        ('j1', 'COMPLETED', 'w1'), ('j2', 'ASSIGNED', 'w1')])
    _set_job_event(env, 'j1', 'c8', 'evt-done')
    _set_job_event(env, 'j2', 'c8', 'evt-open')
    env.gcal.return_value = (False, False, 'timeout')
    first = body_of(decide('c8', 'APPROVE'))
    assert [w['code'] for w in first['warnings']] == ['CALENDAR_CLEANUP_FAILED']
    env.gcal.return_value = (True, False, None)
    replay = body_of(decide('c8', 'APPROVE'))
    assert replay['idempotent_replay'] is True and replay['warnings'] == []
    again = body_of(decide('c8', 'APPROVE'))
    assert again['idempotent_replay'] is True
    assert _deleted_ids(env) == ['evt-open', 'evt-open']      # failed attempt + successful replay
    assert env.job('j1', 'c8')['google_event_id'] == 'evt-done'
    assert env.notify.call_count == 1


# --- 6. timestamps and audit ----------------------------------------------------------------------

def test_request_and_decision_writes_update_updated_at(env):
    env.seed('t1', status='ASSIGNED', updated_at='2026-01-01T00:00:00+00:00')
    assert request_cancel('t1')['statusCode'] == 200
    after_request = env.req('t1')
    assert after_request['updated_at'] != '2026-01-01T00:00:00+00:00'
    assert after_request['updated_at'] == after_request['cancellation_requested_at']
    assert decide('t1', 'APPROVE')['statusCode'] == 200
    after_decision = env.req('t1')
    assert after_decision['updated_at'] == after_decision['cancellation_decision_at']
    assert after_decision['updated_at'] >= after_request['updated_at']


def test_approval_audit_records_pre_cancellation_status(env):
    env.seed('t2', status='ASSIGNED')
    request_cancel('t2')
    decide('t2', 'APPROVE')
    item = env.req('t2')
    approve = [a for a in item['audit_log'] if a.get('decision') == 'APPROVE'][-1]
    assert approve['prior_status'] == 'ASSIGNED'
    assert env.audit.call_args.kwargs['metadata']['prior_status'] == 'ASSIGNED'


def test_denial_and_new_cycle_behaviour_unchanged(env):
    env.seed('t3', status='APPROVED')
    request_cancel('t3')
    first_cycle = env.req('t3')['cancellation_request_id']
    assert body_of(decide('t3', 'DENY'))['new_status'] == 'APPROVED'
    deny = [a for a in env.req('t3')['audit_log'] if a.get('decision') == 'DENY'][-1]
    assert deny['prior_status'] == 'APPROVED'
    request_cancel('t3')
    item = env.req('t3')
    assert item['cancellation_request_id'] != first_cycle
    assert 'cancellation_decision' not in item
    assert body_of(decide('t3', 'APPROVE'))['new_status'] == 'CANCELLED'


# --- final review: completed_at preservation and cascade-failure calendar safety ----------------

class _StaleOrFailingJobTable:
    """Wraps the moto table for common.cascade: serves a stale JOB snapshot and/or fails
    writes for chosen JOB PKs (a read-then-write race or a partial cascade failure)."""

    def __init__(self, table, stale=None, failing=()):
        self._table, self._stale, self._failing = table, stale or {}, set(failing)

    def get_item(self, **kw):
        pk = kw['Key']['PK']
        if pk in self._stale:
            return {'Item': dict(self._stale[pk])}
        return self._table.get_item(**kw)

    def update_item(self, **kw):
        if kw['Key']['PK'] in self._failing:
            raise RuntimeError(RAW_ARN)
        return self._table.update_item(**kw)


def test_completed_at_with_inconsistent_status_is_never_cancelled(env):
    env.seed('f1', status='CANCELLATION_REQUESTED', prior='ASSIGNED', jobs=[('j1', 'ASSIGNED', 'w1')])
    item = env.job('j1', 'f1')
    item.update(google_event_id='evt-done', completed_at='2026-12-15T03:00:57+00:00', visit_notes='done')
    env.table.put_item(Item=item)
    decide('f1', 'APPROVE')
    job = env.job('j1', 'f1')
    assert job['status'] == 'ASSIGNED'                      # completed history not overwritten
    assert job['completed_at'] == '2026-12-15T03:00:57+00:00' and job['visit_notes'] == 'done'
    assert job['google_event_id'] == 'evt-done'
    assert _deleted_ids(env) == []


def test_conditional_write_refuses_visit_completed_after_the_read(env):
    env.seed('f2', status='CANCELLATION_REQUESTED', prior='ASSIGNED', jobs=[('j1', 'ASSIGNED', 'w1')])
    stale = env.job('j1', 'f2')                             # read before completion
    item = dict(stale)
    item.update(google_event_id='evt-done', completed_at='2026-12-15T03:00:57+00:00')
    env.table.put_item(Item=item)                           # completed after the read
    with patch('common.cascade.table', _StaleOrFailingJobTable(env.table, stale={'JOB#j1': stale})):
        b = body_of(decide('f2', 'APPROVE'))
    job = env.job('j1', 'f2')
    assert job['status'] == 'ASSIGNED' and job['completed_at']
    assert 'JOB_CASCADE' in {w['type'] for w in b['warnings']}
    assert _deleted_ids(env) == []
    _assert_safe(b)


def test_partial_cascade_failure_keeps_unconfirmed_visit_event_then_replay_cleans(env):
    env.notify.return_value = {'success': True, 'message': 'Email sent.'}
    env.seed('f3', status='CANCELLATION_REQUESTED', prior='ASSIGNED', google_event_id='evt-parent',
             jobs=[('j1', 'ASSIGNED', 'w1'), ('j2', 'ASSIGNED', 'w1')])
    _set_job_event(env, 'j1', 'f3', 'evt-fail')
    _set_job_event(env, 'j2', 'f3', 'evt-ok')
    with patch('common.cascade.table', _StaleOrFailingJobTable(env.table, failing={'JOB#j1'})):
        b = body_of(decide('f3', 'APPROVE'))
    assert _deleted_ids(env) == ['evt-ok']
    assert env.job('j1', 'f3')['status'] == 'ASSIGNED'
    assert env.job('j1', 'f3')['google_event_id'] == 'evt-fail'
    assert env.req('f3')['google_event_id'] == 'evt-parent'        # parent kept while ambiguous
    codes = [w['code'] for w in b['warnings']]
    assert 'JOB_CASCADE_FAILED' in codes and 'CALENDAR_CLEANUP_SKIPPED' in codes
    _assert_safe(b)
    replay = body_of(decide('f3', 'APPROVE'))                       # reconciliation path
    assert replay['idempotent_replay'] is True and replay['warnings'] == []
    assert sorted(_deleted_ids(env)) == ['evt-fail', 'evt-ok', 'evt-parent']
    assert env.job('j1', 'f3')['status'] == 'CANCELLED'
    assert env.notify.call_count == 1


def test_cascade_exception_keeps_every_event_then_replay_cleans(env):
    env.seed('f4', status='CANCELLATION_REQUESTED', prior='ASSIGNED', google_event_id='evt-parent',
             jobs=[('j1', 'ASSIGNED', 'w1')])
    _set_job_event(env, 'j1', 'f4', 'evt-open')
    with patch('common.cascade.cascade_status_to_job', side_effect=RuntimeError(RAW_ARN)):
        b = body_of(decide('f4', 'APPROVE'))
    assert _deleted_ids(env) == []
    assert env.req('f4')['status'] == 'CANCELLED'
    assert {'JOB_CASCADE_FAILED', 'CALENDAR_CLEANUP_SKIPPED'} <= {w['code'] for w in b['warnings']}
    _assert_safe(b)
    decide('f4', 'APPROVE')
    assert sorted(_deleted_ids(env)) == ['evt-open', 'evt-parent']


@pytest.mark.parametrize("status", [None, '', 'ASSIGNED', 'JOB_CREATED', 'ARCHIVED', 'WEIRD'])
def test_visit_not_confirmed_cancelled_keeps_its_and_parent_event(env, status):
    env.seed('f5', status='CANCELLATION_REQUESTED', prior='ASSIGNED', google_event_id='evt-parent',
             jobs=[('j1', 'ASSIGNED', 'w1')])
    item = env.job('j1', 'f5')
    item['google_event_id'] = 'evt-unconfirmed'
    if status is None:
        item.pop('status', None)
    else:
        item['status'] = status
    env.table.put_item(Item=item)
    with patch('common.cascade.cascade_status_to_job', return_value={'success': True}):
        b = body_of(decide('f5', 'APPROVE'))
    assert _deleted_ids(env) == []
    assert [w['code'] for w in b['warnings']] == ['CALENDAR_CLEANUP_SKIPPED']


def test_shared_id_between_completed_and_cancelled_visits_is_kept(env):
    env.seed('f6', status='CANCELLATION_REQUESTED', prior='ASSIGNED', completed_count=1, jobs=[
        ('j1', 'COMPLETED', 'w1'), ('j2', 'ASSIGNED', 'w1'), ('j3', 'ASSIGNED', 'w1')])
    _set_job_event(env, 'j1', 'f6', 'evt-shared')
    _set_job_event(env, 'j2', 'f6', 'evt-shared')
    _set_job_event(env, 'j3', 'f6', 'evt-own')
    decide('f6', 'APPROVE')
    assert _deleted_ids(env) == ['evt-own']
    assert env.job('j1', 'f6')['google_event_id'] == 'evt-shared'
    assert env.job('j2', 'f6')['google_event_id'] == 'evt-shared'


def test_parent_event_kept_when_a_visit_is_completed(env):
    env.seed('f7', status='CANCELLATION_REQUESTED', prior='ASSIGNED', google_event_id='evt-parent',
             completed_count=1, jobs=[('j1', 'COMPLETED', 'w1'), ('j2', 'ASSIGNED', 'w1')])
    _set_job_event(env, 'j2', 'f7', 'evt-open')
    b = body_of(decide('f7', 'APPROVE'))
    assert _deleted_ids(env) == ['evt-open']
    assert env.req('f7')['google_event_id'] == 'evt-parent'
    assert b['warnings'] == []
