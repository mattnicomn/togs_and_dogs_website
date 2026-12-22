"""N3: distinct single-visit cancellations on one booking each get their own notice.

Before: a visit cancelled on its own (admin bulk on a JOB record) had no cancellation identity, so
the booking-wide 5-minute window suppressed a second visit's notice, and a repeat after 5 minutes
re-sent. Now each operation has a stable ``visit_cancellation_id`` minted in the conditional
cancel write; notices are claim-keyed by visit + operation.
"""
import os
import sys
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'backend'))
sys.path.insert(0, os.path.dirname(__file__))

from common import visit_cancellation as vc  # noqa: E402
from common.notifications import service as svc  # noqa: E402
from test_b2_cascade_safeguards import env, claims_event, notices, TENANT, OTHER  # noqa: E402,F401
from handlers import admin_handler as ah  # noqa: E402


def bulk(env, *job_keys, action='CANCELLED'):
    records = [{'PK': f'JOB#{j}', 'SK': f'REQ#{k}'} for j, k in job_keys]
    return ah.handler(claims_event('/admin/requests', {'action': action, 'records': records}), None)


def seed_two(env, key='S1'):
    env.seed(key, jobs=[('a', 'ASSIGNED', {'occurrence_date': '2030-01-01'}),
                        ('b', 'ASSIGNED', {'occurrence_date': '2030-01-02'})])


def keys(env):
    return [c.args[1]['cancellation_request_id'] for c in notices(env, 'bulk')]


# --- handler: identity and notice keys ----------------------------------------------------------

def test_two_visits_of_one_booking_each_get_their_own_notice(env):
    seed_two(env)
    assert bulk(env, ('a', 'S1'))['statusCode'] == 200
    assert bulk(env, ('b', 'S1'))['statusCode'] == 200
    a_id, b_id = env.job('a', 'S1')['visit_cancellation_id'], env.job('b', 'S1')['visit_cancellation_id']
    assert a_id and b_id and a_id != b_id
    assert keys(env) == [f'visit-a-{a_id}', f'visit-b-{b_id}']
    dates = [c.args[1]['cancellation_summary']['cancelled_dates'] for c in notices(env, 'bulk')]
    assert dates == [['2030-01-01'], ['2030-01-02']]
    assert all(c.args[1]['cancellation_summary']['scope'] == 'VISIT' for c in notices(env, 'bulk'))


def test_both_visits_in_one_bulk_request_get_distinct_notices(env):
    seed_two(env, 'S2')
    assert bulk(env, ('a', 'S2'), ('b', 'S2'))['statusCode'] == 200
    assert len(set(keys(env))) == 2


def test_a_retry_writes_nothing_and_reuses_the_same_notice_key(env):
    seed_two(env, 'S3')
    bulk(env, ('a', 'S3'))
    first = env.job('a', 'S3')
    res = bulk(env, ('a', 'S3'))
    assert res['statusCode'] == 200
    assert env.job('a', 'S3') == first                                   # no second write or audit entry
    k = keys(env)
    assert len(k) == 2 and k[0] == k[1]                                  # same claim key -> idempotent
    repeat = notices(env, 'bulk')[1].args[1]['cancellation_summary']
    assert repeat == {'scope': 'VISIT', 'source': 'VISIT', 'cancelled_dates': ['2030-01-01'], 'completed_count': 0}


def test_a_separate_cancellation_cycle_gets_a_new_identity(env):
    seed_two(env, 'S4')
    bulk(env, ('a', 'S4'))
    first_id = env.job('a', 'S4')['visit_cancellation_id']
    bulk(env, ('a', 'S4'), action='ASSIGNED')                         # visit restored
    assert env.job('a', 'S4')['status'] == 'ASSIGNED'
    bulk(env, ('a', 'S4'))
    second_id = env.job('a', 'S4')['visit_cancellation_id']
    assert second_id != first_id
    assert keys(env) == [f'visit-a-{first_id}', f'visit-a-{second_id}']


def test_a_legacy_cancelled_visit_without_identity_is_never_re_notified(env):
    env.seed('S5', jobs=[('a', 'CANCELLED', {'occurrence_date': '2030-01-01'})])
    res = bulk(env, ('a', 'S5'))
    assert res['statusCode'] == 200 and notices(env, 'bulk') == []
    assert 'visit_cancellation_id' not in env.job('a', 'S5')


def test_booking_level_cancellation_paths_are_unchanged(env):
    env.seed('S6', jobs=[('a', 'ASSIGNED', {'occurrence_date': '2030-01-01'})])
    env.act('bulk', 'S6', 'CANCELLED')
    (call,) = notices(env, 'bulk')
    assert call.args[1]['cancellation_request_id'].startswith('direct-')


# --- the conditional write: concurrency and tenant pin ------------------------------------------

def test_concurrent_duplicates_mint_one_identity(env):
    seed_two(env, 'C1')
    stale = env.job('a', 'C1')
    ids = iter(['op-1', 'op-2'])
    o1, r1, id1 = vc.cancel_single_visit(env.table, dict(stale), 'JOB#a', 'REQ#C1', 'x', 'now', None, mint=lambda: next(ids))
    o2, r2, id2 = vc.cancel_single_visit(env.table, dict(stale), 'JOB#a', 'REQ#C1', 'y', 'now', None, mint=lambda: next(ids))
    assert (o1, id1) == (vc.OUTCOME_CANCELLED, 'op-1')
    assert (o2, id2) == (vc.OUTCOME_REPEAT, 'op-1')                      # loser reuses the winner's id
    assert env.job('a', 'C1')['visit_cancellation_id'] == 'op-1'
    assert vc.notice_record(r1, 'JOB#a', id1)['cancellation_request_id'] == vc.notice_record(r2, 'JOB#a', id2)['cancellation_request_id']


def test_tenant_change_between_read_and_write_writes_nothing(env):
    seed_two(env, 'C2')
    stale = env.job('a', 'C2')
    moved = dict(stale, company_id=OTHER)
    env.table.put_item(Item=moved)
    outcome, record, op_id = vc.cancel_single_visit(env.table, stale, 'JOB#a', 'REQ#C2', 'x', 'now', None)
    assert (outcome, record, op_id) == (vc.OUTCOME_FAILED, None, None)
    assert env.job('a', 'C2')['status'] == 'ASSIGNED' and 'visit_cancellation_id' not in env.job('a', 'C2')


def test_unexpected_write_error_is_a_failure_not_a_cancellation():
    table = MagicMock()
    table.update_item.side_effect = RuntimeError('throttled')
    outcome, record, op_id = vc.cancel_single_visit(table, {'status': 'ASSIGNED', 'company_id': TENANT},
                                                    'JOB#a', 'REQ#r', 'x', 'now', None)
    assert outcome == vc.OUTCOME_FAILED and record is None


def test_direct_call_on_a_legacy_cancelled_visit_returns_no_identity():
    table = MagicMock()
    outcome, record, op_id = vc.cancel_single_visit(table, {'status': 'CANCELLED', 'company_id': TENANT},
                                                    'JOB#a', 'REQ#r', 'x', 'now', None)
    assert (outcome, op_id) == (vc.OUTCOME_REPEAT_LEGACY, None)
    table.update_item.assert_not_called()
    outcome, _, op_id = vc.cancel_single_visit(table, {'status': 'CANCELLED', 'company_id': TENANT,
                                                       'visit_cancellation_id': 'op-9'}, 'JOB#a', 'REQ#r', 'x', 'now', None)
    assert (outcome, op_id) == (vc.OUTCOME_REPEAT, 'op-9')


def test_notice_record_requires_an_identity():
    assert vc.notice_record({'status': 'CANCELLED'}, 'JOB#a', None) is None
    assert vc.notice_record({'status': 'CANCELLED'}, 'REQ#x', 'op') is None


# --- the real notification service: claims, tenant/recipient scope, retries -----------------------

from test_n1_cancellation_notice_accuracy import service_env, _record, CLIENT_EMAIL, STAFF_EMAIL, ADMIN  # noqa: E402,F401


def _visit_notice(jid, op, **extra):
    rec = _record(PK=f'JOB#{jid}', SK='REQ#req-n1', job_id=jid, occurrence_date='2030-01-02', **extra)
    rec.pop('cancellation_request_id')
    with patch('common.db.get_item', return_value=None):            # parent read: not needed here
        return vc.notice_record(rec, f'JOB#{jid}', op)


def _send(record):
    with patch('common.db.get_item', return_value=None):
        return svc.notify_event('VISIT_CANCELLED', record)


def test_two_visits_within_five_minutes_are_both_delivered_to_every_recipient(service_env):
    _send(_visit_notice('a', 'op-a'))
    _send(_visit_notice('b', 'op-b'))
    sent = [c.kwargs['recipients'][0] for c in service_env.send_email.call_args_list]
    assert sorted(sent) == sorted([CLIENT_EMAIL, STAFF_EMAIL, ADMIN] * 2)


def test_a_retry_of_the_same_operation_sends_nothing_new(service_env):
    _send(_visit_notice('a', 'op-a'))
    res = _send(_visit_notice('a', 'op-a'))
    assert service_env.send_email.call_count == 3 and res['success'] is True


def test_a_failed_send_stays_retryable_for_that_recipient_only(service_env):
    calls = {'n': 0}

    def flaky(recipients, **kw):
        calls['n'] += 1
        ok = not (recipients == [STAFF_EMAIL] and calls['n'] <= 3)
        return {'delivered': ok, 'mode': 'external_provider', 'provider': 'postmark',
                'message_id': f"m{calls['n']}" if ok else None, 'message': 'sent' if ok else 'provider error'}
    service_env.send_email.side_effect = flaky
    _send(_visit_notice('a', 'op-a'))
    _send(_visit_notice('a', 'op-a'))
    sent = [c.kwargs['recipients'][0] for c in service_env.send_email.call_args_list]
    assert sent.count(STAFF_EMAIL) == 2 and sent.count(CLIENT_EMAIL) == 1 and sent.count(ADMIN) == 1


def test_the_same_operation_in_another_tenant_is_a_separate_claim(service_env):
    _send(_visit_notice('a', 'op-a'))
    _send(_visit_notice('a', 'op-a', company_id='test_tenant_alpha'))
    assert service_env.send_email.call_count == 6


def test_notices_without_an_identity_keep_the_five_minute_window(service_env):
    # The fixture mocks the ledger the window reads, so drive the window decision directly.
    rec = _record()
    rec.pop('cancellation_request_id')
    with patch.object(svc, '_is_recent_duplicate', return_value=True) as window:
        _send(rec)                                                    # unidentified: window applies
        assert service_env.send_email.call_count == 0 and window.call_count == 3
        window.reset_mock()
        _send(_visit_notice('a', 'op-a'))                             # identified: claims, not the window
        assert window.call_count == 0 and service_env.send_email.call_count == 3
