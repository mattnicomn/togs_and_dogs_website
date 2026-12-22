"""N3 race review: a single-visit cancellation only applies to the exact visit lifecycle it read.

A visit cancelled on its own (admin bulk on a JOB record) must not cancel a completed or started
visit, must not win against a concurrent Start / Complete / reassignment / restore, and must leave
the calendar event of a protected visit in place. The concurrent write is injected between the
handler's read and its conditional write (at the moment the operation id is minted).
"""
import json
import os
import sys
import uuid
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'backend'))
sys.path.insert(0, os.path.dirname(__file__))

from common import visit_cancellation as vc  # noqa: E402
from test_b2_cascade_safeguards import env, claims_event, notices, TENANT, STARTED, DONE  # noqa: E402,F401
from handlers import admin_handler as ah  # noqa: E402

T0 = '2030-01-01T10:00:00+00:00'
T1 = '2030-01-01T11:00:00+00:00'


def bulk(env, key, job='a', action='CANCELLED'):
    body = {'action': action, 'records': [{'PK': f'JOB#{job}', 'SK': f'REQ#{key}'}]}
    res = ah.handler(claims_event('/admin/requests', body), None)
    assert res['statusCode'] == 200
    return json.loads(res['body'])


def seed(env, key, status='ASSIGNED', **extra):
    attrs = {'occurrence_date': '2030-01-01', 'google_event_id': 'evt-a', 'updated_at': T0,
             'assigned_to_email': 'sam@example.test'}
    attrs.update(extra)
    env.seed(key, jobs=[('a', status, attrs)])


def concurrently(env, key, **changes):
    """Apply ``changes`` to visit a/key right before the cancel's conditional write (when the
    handler's single-visit cancel mints its operation id, i.e. after its read)."""
    real = vc.cancel_single_visit

    def hook():
        names = {f'#k{i}': k for i, k in enumerate(changes)}
        values = {f':v{i}': v for i, v in enumerate(changes.values())}
        env.table.update_item(Key={'PK': 'JOB#a', 'SK': f'REQ#{key}'},
                              UpdateExpression='SET ' + ', '.join(f'#k{i} = :v{i}' for i in range(len(changes))),
                              ExpressionAttributeNames=names, ExpressionAttributeValues=values)
        return str(uuid.uuid4())

    def racing(*args, **kwargs):
        assert 'mint' not in kwargs
        return real(*args, mint=hook, **kwargs)
    return patch.object(vc, 'cancel_single_visit', side_effect=racing)


def assert_untouched(env, key, before, res, code=None):
    after = env.job('a', key)
    assert after['status'] != 'CANCELLED'
    assert 'visit_cancellation_id' not in after
    assert after.get('audit_log') == before.get('audit_log')
    assert after['google_event_id'] == 'evt-a'                       # calendar event kept
    assert notices(env, 'bulk') == []
    env.side.ah_delete.assert_not_called()
    assert res['success'] == 0
    if code:
        assert [f.get('code') for f in res['failures']] == [code]


# --- refused before any write -------------------------------------------------------------------

def test_a_completed_visit_is_refused_and_keeps_its_calendar_event(env):
    seed(env, 'P1', 'COMPLETED', completed_at=DONE)
    before = env.job('a', 'P1')
    res = bulk(env, 'P1')
    assert env.job('a', 'P1') == before
    assert_untouched(env, 'P1', before, res, vc.OUTCOME_REFUSED_COMPLETED)


def test_a_visit_with_completed_at_is_refused_whatever_its_status(env):
    seed(env, 'P2', 'ASSIGNED', completed_at=DONE)
    before = env.job('a', 'P2')
    res = bulk(env, 'P2')
    assert env.job('a', 'P2') == before
    assert_untouched(env, 'P2', before, res, vc.OUTCOME_REFUSED_COMPLETED)


@pytest.mark.parametrize('status,extra', [('IN_PROGRESS', {}), ('ASSIGNED', {'started_at': STARTED}),
                                          ('IN_PROGRESS', {'started_at': STARTED})])
def test_an_in_progress_visit_is_refused_and_keeps_its_calendar_event(env, status, extra):
    seed(env, 'P3', status, **extra)
    before = env.job('a', 'P3')
    res = bulk(env, 'P3')
    assert env.job('a', 'P3') == before
    assert_untouched(env, 'P3', before, res, vc.OUTCOME_REFUSED_IN_PROGRESS)


def test_a_visit_without_a_status_is_refused():
    from unittest.mock import MagicMock
    table = MagicMock()
    for job in ({'company_id': TENANT}, {'company_id': TENANT, 'status': ''}, {'company_id': TENANT, 'status': 7}):
        assert vc.cancel_single_visit(table, job, 'JOB#a', 'REQ#r', 'x', 'now', None) == (vc.OUTCOME_REFUSED_UNKNOWN, None, None)
    table.update_item.assert_not_called()


# --- concurrent writes between the read and the conditional write -------------------------------

def test_a_concurrent_start_prevents_the_cancel(env):
    seed(env, 'R1')
    before = env.job('a', 'R1')
    with concurrently(env, 'R1', status='IN_PROGRESS', started_at=STARTED, updated_at=T1):
        res = bulk(env, 'R1')
    assert env.job('a', 'R1')['status'] == 'IN_PROGRESS'
    assert_untouched(env, 'R1', before, res, vc.OUTCOME_REFUSED_IN_PROGRESS)


def test_a_concurrent_complete_prevents_the_cancel(env):
    seed(env, 'R2')
    before = env.job('a', 'R2')
    with concurrently(env, 'R2', status='COMPLETED', completed_at=DONE, updated_at=T1):
        res = bulk(env, 'R2')
    assert env.job('a', 'R2')['status'] == 'COMPLETED'
    assert_untouched(env, 'R2', before, res, vc.OUTCOME_REFUSED_COMPLETED)


@pytest.mark.parametrize('changes', [{'started_at': STARTED}, {'completed_at': DONE}])
def test_a_lone_start_or_complete_timestamp_prevents_the_cancel(env, changes):
    # Each timestamp condition is load-bearing on its own (status and updated_at unchanged).
    seed(env, 'R3')
    before = env.job('a', 'R3')
    with concurrently(env, 'R3', **changes):
        res = bulk(env, 'R3')
    assert all(env.job('a', 'R3')[k] == v for k, v in changes.items())   # the race happened
    assert_untouched(env, 'R3', before, res)
    assert res['failed'] + res['skipped'] == 1


@pytest.mark.parametrize('changes', [
    {'worker_id': 'w2', 'assigned_to_email': 'other@example.test', 'updated_at': T1},   # realistic
    {'worker_id': 'w2'},                                                                # each pin alone
    {'assigned_to_email': 'other@example.test'},
])
def test_a_concurrent_reassignment_never_notifies_the_wrong_staff_member(env, changes):
    seed(env, 'R4')
    before = env.job('a', 'R4')
    with concurrently(env, 'R4', **changes):
        res = bulk(env, 'R4')
    assert all(env.job('a', 'R4')[k] == v for k, v in changes.items())   # the race happened
    assert env.job('a', 'R4')['status'] == 'ASSIGNED'
    assert_untouched(env, 'R4', before, res)


def test_a_reassignment_of_an_unassigned_visit_prevents_the_cancel(env):
    env.seed('R5', jobs=[('a', 'APPROVED', {'occurrence_date': '2030-01-01', 'google_event_id': 'evt-a',
                                            'worker_id': None, 'updated_at': T0})])
    env.table.update_item(Key={'PK': 'JOB#a', 'SK': 'REQ#R5'}, UpdateExpression='REMOVE worker_id')
    before = env.job('a', 'R5')
    with concurrently(env, 'R5', worker_id='w2'):
        res = bulk(env, 'R5')
    assert env.job('a', 'R5')['worker_id'] == 'w2'                          # the race happened
    assert_untouched(env, 'R5', before, res)


def test_a_concurrent_status_change_prevents_the_cancel(env):
    seed(env, 'R6')
    before = env.job('a', 'R6')
    with concurrently(env, 'R6', status='APPROVED'):
        res = bulk(env, 'R6')
    assert env.job('a', 'R6')['status'] == 'APPROVED'
    assert_untouched(env, 'R6', before, res)


def test_the_winning_cancel_notifies_the_staff_member_it_read(env):
    seed(env, 'R7')
    res = bulk(env, 'R7')
    assert res['success'] == 1
    (call,) = notices(env, 'bulk')
    assert call.args[1]['worker_id'] == 'w1' and call.args[1]['assigned_to_email'] == 'sam@example.test'
    env.side.ah_delete.assert_called_once()                          # cancellable visit: event removed


# --- a stale cancel against a visit that was cancelled and restored meanwhile --------------------

def test_a_stale_cancel_cannot_cancel_a_restored_visits_newer_lifecycle(env):
    seed(env, 'L1')
    stale = env.job('a', 'L1')
    assert bulk(env, 'L1')['success'] == 1                             # first cycle: cancelled
    first_id = env.job('a', 'L1')['visit_cancellation_id']
    assert bulk(env, 'L1', action='ASSIGNED')['success'] == 1          # restored: a newer lifecycle
    restored = env.job('a', 'L1')
    assert restored['status'] == 'ASSIGNED'
    outcome, record, op_id = vc.cancel_single_visit(env.table, dict(stale), 'JOB#a', 'REQ#L1', 'x', T1, None)
    assert (outcome, record, op_id) == (vc.OUTCOME_FAILED, None, None)
    assert env.job('a', 'L1') == restored                              # newer lifecycle untouched
    assert restored['visit_cancellation_id'] == first_id


@pytest.mark.parametrize('changes', [{'updated_at': T1}, {'visit_cancellation_id': 'op-old'}])
def test_each_lifecycle_pin_is_load_bearing(env, changes):
    # Same status, staff and tenant as read: only the lifecycle markers differ.
    seed(env, 'L2')
    stale = env.job('a', 'L2')
    names = {f'#k{i}': k for i, k in enumerate(changes)}
    values = {f':v{i}': v for i, v in enumerate(changes.values())}
    env.table.update_item(Key={'PK': 'JOB#a', 'SK': 'REQ#L2'},
                          UpdateExpression='SET ' + ', '.join(f'#k{i} = :v{i}' for i in range(len(changes))),
                          ExpressionAttributeNames=names, ExpressionAttributeValues=values)
    current = env.job('a', 'L2')
    outcome, _, _ = vc.cancel_single_visit(env.table, dict(stale), 'JOB#a', 'REQ#L2', 'x', T1, None)
    assert outcome == vc.OUTCOME_FAILED
    assert env.job('a', 'L2') == current


def test_a_concurrent_identical_cancel_still_reuses_the_winners_identity(env):
    seed(env, 'L3')
    stale = env.job('a', 'L3')
    ids = iter(['op-1', 'op-2'])
    o1, _, id1 = vc.cancel_single_visit(env.table, dict(stale), 'JOB#a', 'REQ#L3', 'x', T1, None, mint=lambda: next(ids))
    o2, _, id2 = vc.cancel_single_visit(env.table, dict(stale), 'JOB#a', 'REQ#L3', 'y', T1, None, mint=lambda: next(ids))
    assert (o1, id1, o2, id2) == (vc.OUTCOME_CANCELLED, 'op-1', vc.OUTCOME_REPEAT, 'op-1')
