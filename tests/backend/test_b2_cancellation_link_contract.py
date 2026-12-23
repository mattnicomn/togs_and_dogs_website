"""B2 final integrity: one linked-visit contract and a pinned booking tenant.

The cancellation APPROVE guard, the real cascade (require_existing) and calendar cleanup must
agree on which visits belong to a booking (``common.visit_links``), and the decision write is
pinned to the booking's observed tenant tag. Real handler + real cascade on moto; external
providers are mocked by the shared fixture of test_cancellation_decision_safety.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'backend'))
sys.path.insert(0, os.path.dirname(__file__))

from common.visit_links import resolve_linked_visit_ids  # noqa: E402
from handlers import cancellation_handler as ch  # noqa: E402
from test_cancellation_decision_safety import (  # noqa: E402,F401
    env, decide, admin_event, body_of, race, CLIENT, TENANT, OTHER_TENANT)

_DROP = object()
STARTED = '2030-01-01T15:30:00+00:00'


# --- the contract --------------------------------------------------------------------------

@pytest.mark.parametrize('item, expected', [
    ({'job_ids': ['a', 'b']}, ['a', 'b']),                       # plural only
    ({'job_id': 'a'}, ['a']),                                    # singular legacy only
    ({'job_ids': ['a', 'b'], 'job_id': 'a'}, ['a', 'b']),        # both, same id
    ({'job_ids': ['a', 'b'], 'job_id': 'x'}, ['a', 'b', 'x']),   # both, different ids
    ({'job_ids': ['a', 'a', 'b', 'a']}, ['a', 'b']),             # duplicates
    ({'job_ids': {'b', 'a'}}, ['a', 'b']),                       # string set, stable order
    ({'job_ids': []}, []),                                       # empty: parent-only
    ({'job_ids': [], 'job_id': 'x'}, ['x']),
    ({'job_ids': None, 'job_id': None}, []),
    ({}, []),                                                    # legacy parent-only
])
def test_resolution_contract(item, expected):
    assert resolve_linked_visit_ids(item) == expected


@pytest.mark.parametrize('item', [
    {'job_ids': 'a'}, {'job_ids': {'a': 1}}, {'job_ids': 7}, {'job_ids': ['a', None]},
    {'job_ids': ['a', '']}, {'job_ids': ['a', ' a']}, {'job_ids': ['a', 'x#REQ#y']},
    {'job_ids': ['x' * 129]}, {'job_ids': ['a'], 'job_id': ''}, {'job_ids': ['a'], 'job_id': 5},
    None, 'REQ#1',
])
def test_malformed_links_are_unverifiable(item):
    assert resolve_linked_visit_ids(item) is None


# --- helpers ---------------------------------------------------------------------------------

def _seed(env, key, jobs, links=None, parent_event=None, **extra):
    env.seed(key, status='CANCELLATION_REQUESTED', prior='ASSIGNED', google_event_id=parent_event,
             jobs=[(j, s, 'w1') for j, s, *_ in jobs], **extra)
    for j, s, *rest in jobs:
        job = env.job(j, key)
        opts = rest[0] if rest else {}
        job.update({k: v for k, v in opts.items() if v is not _DROP})
        for k in [k for k, v in opts.items() if v is _DROP]:
            job.pop(k, None)
        env.table.put_item(Item=job)
    if links is not None:
        item = env.req(key)
        for k, v in links.items():
            if v is _DROP:
                item.pop(k, None)
            else:
                item[k] = v
        env.table.put_item(Item=item)
    env.update_spy.reset_mock()
    env.get_spy.reset_mock()


def _deleted(env):
    return [c.args[0] for c in env.gcal.call_args_list]


def _assert_nothing_happened(env, key, before_req, jobs_before):
    assert env.req(key) == before_req
    for (jid, k), before in jobs_before.items():
        assert env.job(jid, k) == before
    env.notify.assert_not_called()
    env.gcal.assert_not_called()
    env.audit.assert_not_called()
    env.sns.assert_not_called()


# --- guard, cascade and calendar agree ----------------------------------------------------------

def test_distinct_singular_visit_is_cancelled_and_its_event_removed(env):
    _seed(env, 'L1', [('a', 'ASSIGNED', {'google_event_id': 'evt-a'}),
                      ('x', 'ASSIGNED', {'google_event_id': 'evt-x'})],
          links={'job_ids': ['a'], 'job_id': 'x'})
    res = decide('L1', 'APPROVE')
    assert res['statusCode'] == 200 and body_of(res)['warnings'] == []
    assert env.job('a', 'L1')['status'] == 'CANCELLED'
    assert env.job('x', 'L1')['status'] == 'CANCELLED'        # not skipped by the cascade
    assert sorted(_deleted(env)) == ['evt-a', 'evt-x']        # nor by calendar cleanup


def test_distinct_singular_visit_in_progress_blocks_approval(env):
    _seed(env, 'L2', [('a', 'ASSIGNED'), ('x', 'ASSIGNED', {'started_at': STARTED})],
          links={'job_ids': ['a'], 'job_id': 'x'})
    before = env.req('L2'); jobs = {(j, 'L2'): env.job(j, 'L2') for j in ('a', 'x')}
    res = decide('L2', 'APPROVE')
    assert res['statusCode'] == 409 and body_of(res)['code'] == ch.CODE_VISIT_IN_PROGRESS
    _assert_nothing_happened(env, 'L2', before, jobs)


def test_completed_distinct_singular_visit_keeps_its_history_and_event(env):
    # Legacy pattern: the single visit carries the parent's event id.
    _seed(env, 'L3', [('a', 'ASSIGNED', {'google_event_id': 'evt-a'}),
                      ('x', 'COMPLETED', {'google_event_id': 'evt-parent',
                                          'completed_at': '2030-01-01T16:00:00+00:00'})],
          links={'job_ids': ['a'], 'job_id': 'x'}, parent_event='evt-parent')
    done = env.job('x', 'L3')
    res = decide('L3', 'APPROVE')
    assert res['statusCode'] == 200
    assert env.job('x', 'L3') == done
    assert _deleted(env) == ['evt-a']
    assert env.req('L3')['google_event_id'] == 'evt-parent'


def test_singular_only_legacy_completed_visit_event_is_kept(env):
    _seed(env, 'L4', [('x', 'COMPLETED', {'google_event_id': 'evt-parent',
                                          'completed_at': '2030-01-01T16:00:00+00:00'})],
          links={'job_ids': _DROP, 'job_id': 'x'}, parent_event='evt-parent')
    res = decide('L4', 'APPROVE')
    assert res['statusCode'] == 200
    assert _deleted(env) == []                                # the completed visit's event survives
    assert env.job('x', 'L4')['status'] == 'COMPLETED'


def test_singular_only_legacy_open_visit_is_cancelled(env):
    _seed(env, 'L5', [('x', 'ASSIGNED', {'google_event_id': 'evt-x'})],
          links={'job_ids': _DROP, 'job_id': 'x'})
    res = decide('L5', 'APPROVE')
    assert res['statusCode'] == 200
    assert env.job('x', 'L5')['status'] == 'CANCELLED' and _deleted(env) == ['evt-x']


def test_duplicate_ids_are_read_cascaded_and_cleaned_once(env):
    _seed(env, 'L6', [('a', 'ASSIGNED', {'google_event_id': 'evt-a'})],
          links={'job_ids': ['a', 'a'], 'job_id': 'a'})
    res = decide('L6', 'APPROVE')
    assert res['statusCode'] == 200
    guard_reads = [c for c in env.get_spy.call_args_list
                   if c.kwargs.get('Key', {}).get('PK') == 'JOB#a' and c.kwargs.get('ConsistentRead')]
    # One strong read per pass: the APPROVE guard, the N2 notice snapshots before and after the
    # cascade, and post-commit calendar cleanup (#112); the duplicated ids are never read twice
    # by any pass.
    assert len(guard_reads) == 4
    job_writes = [c for c in env.update_spy.call_args_list
                  if c.kwargs['Key']['PK'] == 'JOB#a' and ':s' in c.kwargs.get('ExpressionAttributeValues', {})]
    assert len(job_writes) == 1
    assert _deleted(env) == ['evt-a']


@pytest.mark.parametrize('missing', ['singular', 'plural'])
def test_missing_linked_visit_in_either_representation_refuses(env, missing):
    links = ({'job_ids': ['a'], 'job_id': 'ghost'} if missing == 'singular'
             else {'job_ids': ['a', 'ghost'], 'job_id': 'a'})
    _seed(env, 'L7', [('a', 'ASSIGNED')], links=links)
    before = env.req('L7'); jobs = {('a', 'L7'): env.job('a', 'L7')}
    res = decide('L7', 'APPROVE')
    assert res['statusCode'] == 409 and body_of(res)['code'] == ch.CODE_VISIT_STATE_UNKNOWN
    _assert_nothing_happened(env, 'L7', before, jobs)
    assert env.job('ghost', 'L7') is None


def test_unreadable_singular_visit_refuses(env):
    from unittest.mock import patch
    _seed(env, 'L8', [('a', 'ASSIGNED'), ('x', 'ASSIGNED')], links={'job_ids': ['a'], 'job_id': 'x'})
    before = env.req('L8'); jobs = {(j, 'L8'): env.job(j, 'L8') for j in ('a', 'x')}
    real = env.table.get_item

    def flaky(*args, **kwargs):
        if kwargs.get('Key', {}).get('PK') == 'JOB#x':
            raise RuntimeError('read failed')
        return real(*args, **kwargs)

    with patch.object(ch.table, 'get_item', side_effect=flaky):
        res = decide('L8', 'APPROVE')
    assert res['statusCode'] == 409 and body_of(res)['code'] == ch.CODE_VISIT_STATE_UNKNOWN
    _assert_nothing_happened(env, 'L8', before, jobs)


def test_foreign_tenant_singular_link_never_blocks_and_is_never_changed(env):
    _seed(env, 'L9', [('a', 'ASSIGNED'),
                      ('x', 'ASSIGNED', {'company_id': OTHER_TENANT, 'started_at': STARTED,
                                         'google_event_id': 'evt-foreign'})],
          links={'job_ids': ['a'], 'job_id': 'x'})
    foreign = env.job('x', 'L9')
    res = decide('L9', 'APPROVE')
    assert res['statusCode'] == 200
    assert env.job('x', 'L9') == foreign and 'evt-foreign' not in _deleted(env)
    assert OTHER_TENANT not in res['body']


@pytest.mark.parametrize('links', [{'job_ids': _DROP}, {'job_ids': []}, {'job_ids': None}])
def test_parent_only_legacy_booking_cancels_its_own_event(env, links):
    _seed(env, 'L10', [], links=links, parent_event='evt-parent')
    res = decide('L10', 'APPROVE')
    assert res['statusCode'] == 200 and _deleted(env) == ['evt-parent']


def test_cascade_writes_nothing_for_unverifiable_links(env):
    from common.cascade import cascade_status_to_job
    _seed(env, 'L11', [('a', 'ASSIGNED')], links={'job_ids': ['a', 7]})
    result = cascade_status_to_job(env.req('L11'), 'CANCELLED', require_existing=True)
    assert result['success'] is False and result['malformed_links'] is True
    env.update_spy.assert_not_called()


def test_replay_with_links_corrupted_after_commit_changes_nothing_further(env):
    """A replay does not re-run the guard; unverifiable links must still not mutate anything."""
    _seed(env, 'L12', [('a', 'ASSIGNED', {'google_event_id': 'evt-a'})], parent_event='evt-p')
    env.gcal.return_value = (False, False, 'timeout')        # first cleanup fails
    assert decide('L12', 'APPROVE')['statusCode'] == 200
    item = env.req('L12'); item['job_ids'] = ['a', 'bad id']; env.table.put_item(Item=item)
    env.gcal.reset_mock(); env.gcal.return_value = (True, False, None)
    a_before = env.job('a', 'L12'); env.update_spy.reset_mock()
    replay = decide('L12', 'APPROVE')
    b = body_of(replay)
    assert b['idempotent_replay'] is True
    assert _deleted(env) == []                                # every event kept as ambiguous
    assert env.job('a', 'L12') == a_before
    assert not [c for c in env.update_spy.call_args_list if c.kwargs['Key']['PK'].startswith('JOB#')]
    assert {'JOB_CASCADE_FAILED', 'CALENDAR_CLEANUP_SKIPPED'} <= {w['code'] for w in b['warnings']}
    env.notify.assert_called_once()                           # never re-sent on replay


# --- A. booking tenant pinned in the decision write ----------------------------------------------

@pytest.mark.parametrize('decision', ['APPROVE', 'DENY'])
def test_tenant_change_between_read_and_write_applies_nothing(env, decision):
    _seed(env, 'T1', [('a', 'ASSIGNED', {'google_event_id': 'evt-a'})], parent_event='evt-p')
    jobs = {('a', 'T1'): env.job('a', 'T1')}

    def retag():
        item = env.req('T1'); item['company_id'] = OTHER_TENANT; env.table.put_item(Item=item)

    with race(retag):
        res = decide('T1', decision)
    assert res['statusCode'] in (403, 409)
    after = env.req('T1')
    assert after['status'] == 'CANCELLATION_REQUESTED' and after['company_id'] == OTHER_TENANT
    assert 'cancellation_decision' not in after and 'sync_failures' not in after
    for (jid, k), before in jobs.items():
        assert env.job(jid, k) == before
    env.notify.assert_not_called(); env.gcal.assert_not_called()
    env.audit.assert_not_called(); env.sns.assert_not_called()
    assert OTHER_TENANT not in res['body']


def test_legacy_untagged_booking_is_decided_without_assigning_ownership(env):
    _seed(env, 'T2', [('a', 'ASSIGNED', {'company_id': _DROP})], links=None)
    item = env.req('T2'); item.pop('company_id'); env.table.put_item(Item=item)
    res = decide('T2', 'APPROVE')
    assert res['statusCode'] == 200
    after = env.req('T2')
    assert after['status'] == 'CANCELLED' and 'company_id' not in after
    assert env.job('a', 'T2')['status'] == 'CANCELLED'


def test_tag_added_to_untagged_booking_before_the_write_applies_nothing(env):
    _seed(env, 'T3', [('a', 'ASSIGNED', {'company_id': _DROP})])
    item = env.req('T3'); item.pop('company_id'); env.table.put_item(Item=item)
    before_job = env.job('a', 'T3')

    def tag():
        cur = env.req('T3'); cur['company_id'] = OTHER_TENANT; env.table.put_item(Item=cur)

    with race(tag):
        res = decide('T3', 'APPROVE')
    assert res['statusCode'] in (403, 409)
    assert env.req('T3')['status'] == 'CANCELLATION_REQUESTED'
    assert env.job('a', 'T3') == before_job
    env.notify.assert_not_called(); env.gcal.assert_not_called(); env.audit.assert_not_called()
