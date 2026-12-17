"""B2 (owner decision 2026-12-17): cancellation APPROVE is refused while a visit is in progress.

An already-started visit may still be completed while a cancellation is pending, so the
APPROVE cascade must never cancel it mid-visit (and delete its calendar event). DENY is
unaffected. Reuses the moto fixture of test_cancellation_decision_safety (real writes).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'backend'))
sys.path.insert(0, os.path.dirname(__file__))

from handlers import cancellation_handler as ch  # noqa: E402
from test_cancellation_decision_safety import env, decide, body_of, OTHER_TENANT  # noqa: E402,F401


def _start(env, job_id, key, **extra):
    item = env.job(job_id, key)
    item.update({'started_at': '2030-01-01T15:30:00+00:00', 'started_by': 'w1'}, **extra)
    env.table.put_item(Item=item)


def test_approve_is_refused_while_a_visit_is_in_progress_and_nothing_changes(env):
    env.seed('p1', status='CANCELLATION_REQUESTED', prior='ASSIGNED',
             jobs=[('a', 'ASSIGNED', 'w1'), ('b', 'ASSIGNED', 'w1')])
    _start(env, 'a', 'p1')
    before = (env.req('p1'), env.job('a', 'p1'), env.job('b', 'p1'))
    res = decide('p1', 'APPROVE')
    b = body_of(res)
    assert res['statusCode'] == 409 and b['code'] == ch.CODE_VISIT_IN_PROGRESS
    assert b['current_status'] == 'CANCELLATION_REQUESTED'
    assert (env.req('p1'), env.job('a', 'p1'), env.job('b', 'p1')) == before
    env.notify.assert_not_called()
    env.gcal.assert_not_called()
    env.audit.assert_not_called()


def test_approve_succeeds_after_the_in_progress_visit_is_completed(env):
    env.seed('p2', status='CANCELLATION_REQUESTED', prior='ASSIGNED',
             jobs=[('a', 'ASSIGNED', 'w1'), ('b', 'ASSIGNED', 'w1')])
    _start(env, 'a', 'p2', status='COMPLETED', completed_at='2030-01-01T16:00:00+00:00')
    res = decide('p2', 'APPROVE')
    assert res['statusCode'] == 200 and body_of(res)['new_status'] == 'CANCELLED'
    assert env.job('a', 'p2')['status'] == 'COMPLETED'
    assert env.job('b', 'p2')['status'] == 'CANCELLED'


def test_approve_with_only_unstarted_visits_is_unchanged(env):
    env.seed('p3', status='CANCELLATION_REQUESTED', prior='ASSIGNED', jobs=[('a', 'ASSIGNED', 'w1')])
    res = decide('p3', 'APPROVE')
    assert res['statusCode'] == 200
    assert env.job('a', 'p3')['status'] == 'CANCELLED'


def test_deny_is_not_blocked_by_an_in_progress_visit(env):
    env.seed('p4', status='CANCELLATION_REQUESTED', prior='ASSIGNED', jobs=[('a', 'ASSIGNED', 'w1')])
    _start(env, 'a', 'p4')
    res = decide('p4', 'DENY')
    assert res['statusCode'] == 200 and body_of(res)['new_status'] == 'ASSIGNED'
    assert env.job('a', 'p4')['started_at'] == '2030-01-01T15:30:00+00:00'


def test_another_tenants_started_record_does_not_block(env):
    env.seed('p5', status='CANCELLATION_REQUESTED', prior='ASSIGNED', jobs=[('a', 'ASSIGNED', 'w1')])
    _start(env, 'a', 'p5', company_id=OTHER_TENANT)
    assert ch._visits_in_progress(env.req('p5'), 'p5') == []


def test_approve_after_every_visit_completed_changes_no_visit(env):
    env.seed('p7', status='CANCELLATION_REQUESTED', prior='ASSIGNED',
             jobs=[('a', 'ASSIGNED', 'w1'), ('b', 'ASSIGNED', 'w1')])
    for jid in ('a', 'b'):
        _start(env, jid, 'p7', status='COMPLETED', completed_at='2030-01-01T16:00:00+00:00')
    before = (env.job('a', 'p7'), env.job('b', 'p7'))
    res = decide('p7', 'APPROVE')
    assert res['statusCode'] == 200 and body_of(res)['new_status'] == 'CANCELLED'
    after = (env.job('a', 'p7'), env.job('b', 'p7'))
    assert [j['status'] for j in after] == ['COMPLETED', 'COMPLETED']
    assert [j['completed_at'] for j in after] == [j['completed_at'] for j in before]


def test_unverifiable_visit_identity_fails_safe_before_any_change(env):
    env.seed('p8', status='CANCELLATION_REQUESTED', prior='ASSIGNED', jobs=[('a', 'ASSIGNED', 'w1')])
    item = env.req('p8')
    item['job_ids'] = ['a', 7]                      # a malformed linked id
    env.table.put_item(Item=item)
    res = decide('p8', 'APPROVE')
    assert res['statusCode'] == 409 and body_of(res)['code'] == ch.CODE_VISIT_STATE_UNKNOWN
    assert env.req('p8')['status'] == 'CANCELLATION_REQUESTED'
    env.notify.assert_not_called()
    env.gcal.assert_not_called()


def test_unreadable_visit_fails_safe_before_any_change(env):
    from unittest.mock import patch
    env.seed('p9', status='CANCELLATION_REQUESTED', prior='ASSIGNED', jobs=[('a', 'ASSIGNED', 'w1')])
    real = env.table.get_item

    def flaky(*args, **kwargs):
        if kwargs.get('Key', {}).get('PK', '').startswith('JOB#'):
            raise RuntimeError('read failed')
        return real(*args, **kwargs)

    with patch.object(ch.table, 'get_item', side_effect=flaky):
        res = decide('p9', 'APPROVE')
    assert res['statusCode'] == 409 and body_of(res)['code'] == ch.CODE_VISIT_STATE_UNKNOWN
    assert env.req('p9')['status'] == 'CANCELLATION_REQUESTED'
    env.notify.assert_not_called()


def test_cancelled_or_missing_visits_do_not_block(env):
    env.seed('p6', status='CANCELLATION_REQUESTED', prior='ASSIGNED',
             jobs=[('a', 'CANCELLED', 'w1')])
    _start(env, 'a', 'p6')
    item = env.req('p6')
    item['job_ids'] = ['a', 'missing']
    assert ch._visits_in_progress(item, 'p6') == []
