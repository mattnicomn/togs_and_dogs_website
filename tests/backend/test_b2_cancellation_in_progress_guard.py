"""B2 (owner decision 2026-12-17): cancellation APPROVE is refused while a visit is in progress.

An already-started visit may still be completed while a cancellation is pending, so the
APPROVE cascade must never cancel it mid-visit (and delete its calendar event). DENY is
unaffected. Reuses the moto fixture of test_cancellation_decision_safety (real writes).
"""
import os
import sys

import pytest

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


def test_cancelled_visits_do_not_block(env):
    env.seed('p6', status='CANCELLATION_REQUESTED', prior='ASSIGNED',
             jobs=[('a', 'CANCELLED', 'w1')])
    _start(env, 'a', 'p6')
    assert ch._visits_in_progress(env.req('p6'), 'p6') == []


# ---------------------------------------------------------------------------
# Codex review of _visits_in_progress: fail-safe link handling
# ---------------------------------------------------------------------------

def _assert_refused_unknown(env, key, res, jobs=()):
    """409 VISIT_STATE_UNKNOWN with no write, audit, SMS, notification or calendar call."""
    b = body_of(res)
    assert res['statusCode'] == 409 and b['code'] == ch.CODE_VISIT_STATE_UNKNOWN
    assert b['current_status'] == 'CANCELLATION_REQUESTED'
    assert env.req(key)['status'] == 'CANCELLATION_REQUESTED'
    assert 'sync_failures' not in env.req(key)
    env.update_spy.assert_not_called()
    env.notify.assert_not_called()
    env.gcal.assert_not_called()
    env.audit.assert_not_called()
    env.sns.assert_not_called()
    assert OTHER_TENANT not in res['body']


def _put_req(env, key, **changes):
    item = env.req(key)
    for k, v in changes.items():
        if v is _DROP:
            item.pop(k, None)
        else:
            item[k] = v
    env.table.put_item(Item=item)
    env.update_spy.reset_mock()


_DROP = object()


def test_missing_linked_visit_refuses_approval_without_any_change(env):
    env.seed('m1', status='CANCELLATION_REQUESTED', prior='ASSIGNED',
             jobs=[('a', 'ASSIGNED', 'w1')], job_ids=['a', 'ghost'])
    env.update_spy.reset_mock()
    before = env.job('a', 'm1')
    res = decide('m1', 'APPROVE')
    _assert_refused_unknown(env, 'm1', res)
    assert env.job('a', 'm1') == before
    assert env.job('ghost', 'm1') is None


def test_unreadable_visit_refuses_approval_without_any_change(env):
    from unittest.mock import patch
    env.seed('m2', status='CANCELLATION_REQUESTED', prior='ASSIGNED', jobs=[('a', 'ASSIGNED', 'w1')])
    env.update_spy.reset_mock()
    real = env.table.get_item

    def no_item_body(*args, **kwargs):
        if kwargs.get('Key', {}).get('PK', '').startswith('JOB#'):
            return {'ResponseMetadata': {}}            # a response without an Item
        return real(*args, **kwargs)

    with patch.object(ch.table, 'get_item', side_effect=no_item_body):
        res = decide('m2', 'APPROVE')
    _assert_refused_unknown(env, 'm2', res)


@pytest.mark.parametrize('links', [
    {'job_ids': 'a'},                 # a string is not a collection of ids
    {'job_ids': {'a': 1}},            # a map
    {'job_ids': 7},                   # a number
    {'job_ids': ['a', None]},
    {'job_ids': ['a', '']},
    {'job_ids': ['a', ' a']},
    {'job_ids': ['a', 'x#REQ#other']},  # key delimiter
    {'job_ids': ['a', 'x' * 200]},
    {'job_ids': ['a'], 'job_id': 5},
    {'job_ids': _DROP, 'job_id': ''},
])
def test_malformed_links_refuse_approval_without_any_change(env, links):
    env.seed('m3', status='CANCELLATION_REQUESTED', prior='ASSIGNED', jobs=[('a', 'ASSIGNED', 'w1')])
    # A malformed id is refused even when a record happens to exist at the key it would address.
    ids = links.get('job_ids') if isinstance(links.get('job_ids'), list) else []
    for jid in ids + [links.get('job_id')]:
        if isinstance(jid, str) and jid != 'a':
            env.table.put_item(Item={'PK': f'JOB#{jid}', 'SK': 'REQ#m3', 'company_id': 'tog_and_dogs',
                                     'status': 'ASSIGNED'})
    _put_req(env, 'm3', **links)
    assert ch._visits_in_progress(env.req('m3'), 'm3') == [ch.UNKNOWN_VISIT]
    _assert_refused_unknown(env, 'm3', decide('m3', 'APPROVE'))
    assert env.job('a', 'm3')['status'] == 'ASSIGNED'


@pytest.mark.parametrize('tag', [None, '', ' tog_and_dogs', 7])
def test_booking_without_a_verifiable_owner_fails_safe(env, tag):
    env.seed('m4', status='CANCELLATION_REQUESTED', prior='ASSIGNED', jobs=[('a', 'ASSIGNED', 'w1')])
    item = env.req('m4')
    item['company_id'] = tag
    assert ch._visits_in_progress(item, 'm4') == [ch.UNKNOWN_VISIT]
    env.table.put_item(Item=item)
    env.update_spy.reset_mock()
    res = decide('m4', 'APPROVE')
    assert res['statusCode'] in (403, 409)            # tenant check or the visit guard
    assert env.req('m4')['status'] == 'CANCELLATION_REQUESTED'
    env.update_spy.assert_not_called()
    env.notify.assert_not_called()
    env.gcal.assert_not_called()


@pytest.mark.parametrize('tag', [None, '', ' x'])
def test_visit_with_an_unresolved_tenant_tag_fails_safe(env, tag):
    env.seed('m5', status='CANCELLATION_REQUESTED', prior='ASSIGNED', jobs=[('a', 'ASSIGNED', 'w1')])
    j = env.job('a', 'm5')
    j['company_id'] = tag
    env.table.put_item(Item=j)
    env.update_spy.reset_mock()
    _assert_refused_unknown(env, 'm5', decide('m5', 'APPROVE'))
    assert env.job('a', 'm5') == j


def test_confirmed_other_tenant_record_never_blocks_and_is_never_changed(env):
    env.seed('m6', status='CANCELLATION_REQUESTED', prior='ASSIGNED',
             jobs=[('a', 'ASSIGNED', 'w1'), ('f', 'ASSIGNED', 'w1')])
    _start(env, 'f', 'm6', company_id=OTHER_TENANT, google_event_id='evt-foreign')
    foreign = env.job('f', 'm6')
    res = decide('m6', 'APPROVE')
    assert res['statusCode'] == 200 and body_of(res)['new_status'] == 'CANCELLED'
    assert env.job('a', 'm6')['status'] == 'CANCELLED'
    assert env.job('f', 'm6') == foreign                       # never mutated
    deleted = [c.args[0] for c in env.gcal.call_args_list]
    assert 'evt-foreign' not in deleted
    assert OTHER_TENANT not in res['body']                     # no tenant disclosure


def test_every_linked_visit_is_read_strongly_consistently(env):
    env.seed('m7', status='CANCELLATION_REQUESTED', prior='ASSIGNED',
             jobs=[('a', 'ASSIGNED', 'w1'), ('b', 'COMPLETED', 'w1'), ('c', 'ASSIGNED', 'w1')])
    _start(env, 'c', 'm7')
    env.get_spy.reset_mock()
    res = decide('m7', 'APPROVE')
    assert res['statusCode'] == 409 and body_of(res)['code'] == ch.CODE_VISIT_IN_PROGRESS
    job_reads = [c.kwargs for c in env.get_spy.call_args_list
                 if c.kwargs.get('Key', {}).get('PK', '').startswith('JOB#')]
    assert sorted(r['Key']['PK'] for r in job_reads) == ['JOB#a', 'JOB#b', 'JOB#c']
    assert all(r.get('ConsistentRead') is True for r in job_reads)


def test_singular_legacy_job_id_is_checked(env):
    env.seed('m8', status='CANCELLATION_REQUESTED', prior='ASSIGNED', jobs=[('a', 'ASSIGNED', 'w1')])
    _start(env, 'a', 'm8')
    _put_req(env, 'm8', job_ids=_DROP, job_id='a')
    res = decide('m8', 'APPROVE')
    assert res['statusCode'] == 409 and body_of(res)['code'] == ch.CODE_VISIT_IN_PROGRESS
    env.update_spy.assert_not_called()


@pytest.mark.parametrize('links', [{'job_ids': _DROP}, {'job_ids': []}, {'job_ids': None}])
def test_genuine_parent_only_legacy_booking_is_still_approvable(env, links):
    env.seed('m9', status='CANCELLATION_REQUESTED', prior='ASSIGNED')
    _put_req(env, 'm9', **links)
    res = decide('m9', 'APPROVE')
    assert res['statusCode'] == 200 and body_of(res)['new_status'] == 'CANCELLED'


@pytest.mark.parametrize('start_links, late_links', [
    ({'job_ids': ['a']}, {'job_id': 'b'}),                 # a singular link appears late
    ({'job_ids': _DROP}, {'job_ids': ['b']}),             # a parent-only booking gains a link
    ({'job_ids': _DROP}, {'job_id': 'b'}),
])
def test_a_link_attribute_appearing_after_the_guard_read_is_not_decided(env, start_links, late_links):
    from unittest.mock import patch
    env.seed('m11', status='CANCELLATION_REQUESTED', prior='ASSIGNED', jobs=[('a', 'ASSIGNED', 'w1')])
    _put_req(env, 'm11', **start_links)
    env.table.put_item(Item={'PK': 'JOB#b', 'SK': 'REQ#m11', 'company_id': 'tog_and_dogs',
                             'status': 'ASSIGNED', 'started_at': '2030-01-01T15:30:00+00:00'})
    real_guard = ch._visits_in_progress

    def guard_then_link(item, request_id):
        found = real_guard(item, request_id)
        current = env.req('m11')
        current.update(late_links)
        env.table.put_item(Item=current)
        return found

    with patch.object(ch, '_visits_in_progress', side_effect=guard_then_link):
        res = decide('m11', 'APPROVE')
    assert res['statusCode'] == 409 and body_of(res)['code'] == ch.CODE_STATE_CHANGED
    assert env.req('m11')['status'] == 'CANCELLATION_REQUESTED'
    env.notify.assert_not_called()
    env.gcal.assert_not_called()


def test_links_changed_after_the_guard_read_are_not_decided(env):
    from unittest.mock import patch
    env.seed('m10', status='CANCELLATION_REQUESTED', prior='ASSIGNED', jobs=[('a', 'ASSIGNED', 'w1')])
    env.table.put_item(Item={'PK': 'JOB#b', 'SK': 'REQ#m10', 'company_id': 'tog_and_dogs',
                             'status': 'ASSIGNED', 'started_at': '2030-01-01T15:30:00+00:00'})
    real_guard = ch._visits_in_progress

    def guard_then_link_new_visit(item, request_id):
        found = real_guard(item, request_id)
        current = env.req('m10')
        current['job_ids'] = ['a', 'b']                         # a started visit linked late
        env.table.put_item(Item=current)
        env.update_spy.reset_mock()
        return found

    with patch.object(ch, '_visits_in_progress', side_effect=guard_then_link_new_visit):
        res = decide('m10', 'APPROVE')
    assert res['statusCode'] == 409 and body_of(res)['code'] == ch.CODE_STATE_CHANGED
    assert env.req('m10')['status'] == 'CANCELLATION_REQUESTED'
    assert env.job('a', 'm10')['status'] == 'ASSIGNED'
    assert 'sync_failures' not in env.req('m10')
    env.notify.assert_not_called()
    env.gcal.assert_not_called()
    env.audit.assert_not_called()
