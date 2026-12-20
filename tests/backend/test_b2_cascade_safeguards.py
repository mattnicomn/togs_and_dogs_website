"""B2 cascade safeguards: admin bulk CANCELLED, review CANCELLED and Back to Approved.

Real review/admin handlers, the real booking transition (one TransactWriteItems call) and the
real cancellation calendar rules on moto. External providers are mocked.
"""
import json
import os
import sys
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'backend'))

from common import booking_transition as bt  # noqa: E402
from handlers import admin_handler as ah  # noqa: E402
from handlers import cancellation_handler as ch  # noqa: E402
from handlers import review_handler as rv  # noqa: E402

TENANT = 'tog_and_dogs'
OTHER = 'test_tenant_alpha'
CLIENT = 'client-1'
STARTED = '2030-01-01T15:30:00+00:00'
DONE = '2030-01-01T16:00:00+00:00'
PATHS = ['review', 'bulk']


def claims_event(path, body, role='owner', company=TENANT):
    return {'httpMethod': 'POST', 'path': path, 'body': json.dumps(body),
            'requestContext': {'authorizer': {'claims': {
                'sub': 'sub-1', 'email': f'{role}@example.test', 'email_verified': 'true',
                'cognito:groups': role, 'custom:company_id': company}}}}


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv('TENANT_RESOLUTION_MODE', 'multi')
    monkeypatch.delenv('JOB_FUNCTION_NAME', raising=False)
    with mock_aws():
        table = boto3.resource('dynamodb', region_name='us-east-1').create_table(
            TableName='b2-cascade',
            KeySchema=[{'AttributeName': 'PK', 'KeyType': 'HASH'}, {'AttributeName': 'SK', 'KeyType': 'RANGE'}],
            AttributeDefinitions=[{'AttributeName': k, 'AttributeType': 'S'} for k in ('PK', 'SK')],
            BillingMode='PAY_PER_REQUEST')

        def seed(key, status='ASSIGNED', jobs=(), parent_event=None, **over):
            item = {'PK': f'REQ#{key}', 'SK': f'CLIENT#{CLIENT}', 'request_id': key, 'client_id': CLIENT,
                    'company_id': TENANT, 'status': status, 'workflow_type': 'VISIT_BOOKING',
                    'worker_id': 'w1', 'client_name': 'Test Client', 'client_email': 'c@example.test',
                    'start_date': '2030-01-01', 'end_date': '2030-01-02',
                    'job_ids': [j for j, *_ in jobs]}
            if parent_event:
                item['google_event_id'] = parent_event
            item.update(over)
            table.put_item(Item={k: v for k, v in item.items() if v is not bt._ABSENT})
            for j, jstatus, *rest in jobs:
                job = {'PK': f'JOB#{j}', 'SK': f'REQ#{key}', 'request_id': key, 'company_id': TENANT,
                       'status': jstatus, 'worker_id': 'w1', 'worker_name': 'Sam'}
                job.update(rest[0] if rest else {})
                table.put_item(Item={k: v for k, v in job.items() if v is not bt._ABSENT})

        def req(key):
            return table.get_item(Key={'PK': f'REQ#{key}', 'SK': f'CLIENT#{CLIENT}'}, ConsistentRead=True).get('Item')

        def job(j, key):
            return table.get_item(Key={'PK': f'JOB#{j}', 'SK': f'REQ#{key}'}, ConsistentRead=True).get('Item')

        def act(path, key, status):
            if path == 'review':
                body = {'request_id': key, 'client_id': CLIENT, 'status': status}
                return rv.handler(claims_event('/admin/review', body), None)
            body = {'action': status, 'records': [{'PK': f'REQ#{key}', 'SK': f'CLIENT#{CLIENT}'}]}
            return ah.handler(claims_event('/admin/requests', body), None)

        with ExitStack() as stack:
            for target in ('common.db.table', 'common.cascade.table'):
                stack.enter_context(patch(target, table))
            for mod in (rv, ah, ch):
                stack.enter_context(patch.object(mod, 'table', table))
            stack.enter_context(patch('common.entitlement.require_active_tenant', return_value=None))
            side = SimpleNamespace(
                rv_audit=stack.enter_context(patch.object(rv, 'log_action')),
                rv_notify=stack.enter_context(patch.object(rv, 'notify_event', return_value={'success': True, 'message': 'sent'})),
                rv_sync=stack.enter_context(patch.object(rv, 'sync_calendar_event', return_value={'status': 'skipped'})),
                rv_delete=stack.enter_context(patch.object(rv, 'delete_event', return_value=True)),
                ah_audit=stack.enter_context(patch.object(ah, 'log_action')),
                ah_notify=stack.enter_context(patch.object(ah, 'notify_event', return_value={'success': True})),
                ah_sync=stack.enter_context(patch.object(ah, 'sync_calendar_event', return_value={'status': 'skipped'})),
                ah_delete=stack.enter_context(patch.object(ah, 'delete_event', return_value=True)),
                gcal=stack.enter_context(patch('common.google_calendar.delete_event_detailed',
                                               return_value=(True, False, None))),
            )
            yield SimpleNamespace(table=table, seed=seed, req=req, job=job, act=act, side=side)


def body(res):
    return json.loads(res['body'])


def refused_code(path, res):
    if path == 'review':
        assert res['statusCode'] == 409
        return body(res)['code']
    b = body(res)
    assert res['statusCode'] == 200 and b.get('failures')
    return b['failures'][0].get('code')


def notices(env, path):
    m = env.side.rv_notify if path == 'review' else env.side.ah_notify
    return [c for c in m.call_args_list if c.args and c.args[0] == 'VISIT_CANCELLED']


def deleted(env):
    return [c.args[0] for c in env.side.gcal.call_args_list]


def snapshot(env, key, jobs):
    return env.req(key), {j: env.job(j, key) for j in jobs}


def assert_unchanged(env, key, before, path):
    req, jobs = before
    assert env.req(key) == req
    for j, rec in jobs.items():
        assert env.job(j, key) == rec
    assert notices(env, path) == []
    env.side.gcal.assert_not_called()
    env.side.rv_delete.assert_not_called()
    env.side.ah_delete.assert_not_called()


# --- direct cancellation ------------------------------------------------------------------------

@pytest.mark.parametrize('path', PATHS)
def test_direct_cancel_is_atomic_and_preserves_completed_visits(env, path):
    env.seed('c1', jobs=[('a', 'ASSIGNED', {'google_event_id': 'evt-a'}),
                         ('b', 'COMPLETED', {'google_event_id': 'evt-b', 'completed_at': DONE,
                                             'visit_notes': 'done'})])
    done = env.job('b', 'c1')
    res = env.act(path, 'c1', 'CANCELLED')
    assert res['statusCode'] == 200
    parent = env.req('c1')
    assert parent['status'] == 'CANCELLED' and parent['direct_cancellation_id']
    assert env.job('a', 'c1')['status'] == 'CANCELLED'
    assert env.job('b', 'c1') == done                              # history, timestamps, event kept
    assert deleted(env) == ['evt-a']
    sent = notices(env, path)
    assert len(sent) == 1
    assert sent[0].args[1]['cancellation_request_id'] == f"direct-{parent['direct_cancellation_id']}"
    env.side.rv_delete.assert_not_called(); env.side.ah_delete.assert_not_called()


@pytest.mark.parametrize('path', PATHS)
def test_in_progress_visit_refuses_direct_cancel_with_no_change(env, path):
    env.seed('c2', jobs=[('a', 'ASSIGNED', {'started_at': STARTED, 'google_event_id': 'evt-a'}),
                         ('b', 'ASSIGNED')])
    before = snapshot(env, 'c2', ['a', 'b'])
    assert refused_code(path, env.act(path, 'c2', 'CANCELLED')) == bt.CODE_IN_PROGRESS
    assert_unchanged(env, 'c2', before, path)


@pytest.mark.parametrize('path', PATHS)
@pytest.mark.parametrize('case', ['missing', 'null_tag', 'weird_status', 'no_status', 'malformed_links',
                                  'other_booking'])
def test_unverifiable_visits_refuse_direct_cancel_with_no_change(env, path, case):
    jobs = [('a', 'ASSIGNED'), ('b', 'ASSIGNED')]
    over = {}
    if case == 'missing':
        over['job_ids'] = ['a', 'b', 'ghost']
    elif case == 'malformed_links':
        over['job_ids'] = ['a', 'b c']
    env.seed('c3', jobs=jobs, **over)
    b = env.job('b', 'c3')
    if case == 'null_tag':
        b['company_id'] = None
    elif case == 'weird_status':
        b['status'] = 'WEIRD'
    elif case == 'no_status':
        b.pop('status')
    elif case == 'other_booking':
        b['request_id'] = 'someone-else'
    env.table.put_item(Item=b)
    before = snapshot(env, 'c3', ['a', 'b'])
    assert refused_code(path, env.act(path, 'c3', 'CANCELLED')) == bt.CODE_STATE_UNKNOWN
    assert_unchanged(env, 'c3', before, path)
    assert env.job('ghost', 'c3') is None


@pytest.mark.parametrize('path', PATHS)
def test_confirmed_other_tenant_link_is_never_touched(env, path):
    env.seed('c4', jobs=[('a', 'ASSIGNED'),
                         ('f', 'ASSIGNED', {'company_id': OTHER, 'started_at': STARTED,
                                            'google_event_id': 'evt-f'})])
    foreign = env.job('f', 'c4')
    res = env.act(path, 'c4', 'CANCELLED')
    assert res['statusCode'] == 200 and env.req('c4')['status'] == 'CANCELLED'
    assert env.job('f', 'c4') == foreign and 'evt-f' not in deleted(env)
    assert OTHER not in res['body']


def _race(env, mutate):
    """Run ``mutate`` after the plan was built and before the transaction is sent."""
    real = bt.commit_transition

    def racing(table, items):
        mutate()
        return real(table, items)
    return patch.object(bt, 'commit_transition', side_effect=racing)


@pytest.mark.parametrize('path', PATHS)
@pytest.mark.parametrize('change', ['start', 'complete', 'child_tenant', 'parent_status', 'parent_tenant',
                                    'new_link', 'visit_worker', 'parent_worker'])
def test_concurrent_change_between_plan_and_commit_writes_nothing(env, path, change):
    env.seed('c5', jobs=[('a', 'ASSIGNED', {'google_event_id': 'evt-a'}), ('b', 'ASSIGNED')])

    def mutate():
        if change == 'visit_worker':
            j = env.job('b', 'c5')
            j['worker_id'] = 'w2@example.test'
            env.table.put_item(Item=j)
        elif change == 'parent_worker':
            p = env.req('c5')
            p['worker_id'] = 'w2@example.test'
            env.table.put_item(Item=p)
        elif change == 'child_tenant':
            j = env.job('b', 'c5')
            j['company_id'] = OTHER
            env.table.put_item(Item=j)
        elif change in ('start', 'complete'):
            j = env.job('b', 'c5')
            j['started_at'] = STARTED
            if change == 'complete':
                j['status'], j['completed_at'] = 'COMPLETED', DONE
            env.table.put_item(Item=j)
        else:
            p = env.req('c5')
            if change == 'parent_status':
                p['status'] = 'APPROVED'
            elif change == 'parent_tenant':
                p['company_id'] = OTHER
            else:
                p['job_ids'] = ['a', 'b', 'late']
            env.table.put_item(Item=p)

    with _race(env, mutate):
        res = env.act(path, 'c5', 'CANCELLED')
    assert refused_code(path, res) == bt.CODE_STATE_CHANGED
    assert env.job('a', 'c5')['status'] == 'ASSIGNED'               # no partial cancellation
    assert env.req('c5')['status'] in ('ASSIGNED', 'APPROVED')
    assert 'direct_cancellation_id' not in env.req('c5')
    assert notices(env, path) == [] and deleted(env) == []
    if change == 'complete':
        assert env.job('b', 'c5')['status'] == 'COMPLETED'


@pytest.mark.parametrize('path', PATHS)
def test_non_conditional_transaction_failure_writes_nothing(env, path):
    env.seed('c6', jobs=[('a', 'ASSIGNED')])
    before = snapshot(env, 'c6', ['a'])
    err = ClientError({'Error': {'Code': 'InternalServerError', 'Message': 'boom'}}, 'TransactWriteItems')
    with patch.object(env.table.meta.client, 'transact_write_items', side_effect=err):
        res = env.act(path, 'c6', 'CANCELLED')
    if path == 'review':
        assert res['statusCode'] == 500
    else:                                                        # bulk reports it per record
        assert body(res)['failed'] == 1
        assert body(res)['failures'][0]['code'] == bt.CODE_COMMIT_FAILED
    assert_unchanged(env, 'c6', before, path)


@pytest.mark.parametrize('path', PATHS)
def test_legacy_parent_only_booking_cancels_with_its_own_event(env, path):
    env.seed('c7', jobs=[], parent_event='evt-p', job_ids=bt._ABSENT)
    res = env.act(path, 'c7', 'CANCELLED')
    assert res['statusCode'] == 200 and env.req('c7')['status'] == 'CANCELLED'
    assert deleted(env) == ['evt-p'] and len(notices(env, path)) == 1


@pytest.mark.parametrize('path', PATHS)
def test_singular_legacy_job_id_is_cancelled(env, path):
    env.seed('c8', jobs=[('x', 'ASSIGNED', {'google_event_id': 'evt-x'})], job_ids=bt._ABSENT, job_id='x')
    res = env.act(path, 'c8', 'CANCELLED')
    assert res['statusCode'] == 200
    assert env.job('x', 'c8')['status'] == 'CANCELLED' and deleted(env) == ['evt-x']


def test_bulk_cancel_of_a_pending_cancellation_request_is_refused(env):
    env.seed('c9', status='CANCELLATION_REQUESTED', jobs=[('a', 'ASSIGNED')])
    before = snapshot(env, 'c9', ['a'])
    assert refused_code('bulk', env.act('bulk', 'c9', 'CANCELLED')) == bt.CODE_CANCELLATION_PENDING
    assert_unchanged(env, 'c9', before, 'bulk')


# --- limits ---------------------------------------------------------------------------------------

@pytest.mark.parametrize('path', PATHS)
def test_transaction_action_limit_is_enforced_before_any_write(env, path):
    jobs = [(f'j{i}', 'ASSIGNED') for i in range(bt.MAX_TRANSACTION_ACTIONS)]   # 1 + 100 actions
    env.seed('L1', jobs=jobs)
    before = env.req('L1')
    assert refused_code(path, env.act(path, 'L1', 'CANCELLED')) == bt.CODE_TOO_LARGE
    assert env.req('L1') == before
    assert all(env.job(j, 'L1')['status'] == 'ASSIGNED' for j, _ in jobs)


@pytest.mark.parametrize('path', PATHS)
def test_exactly_the_action_limit_commits_in_one_transaction(env, path):
    jobs = [(f'j{i}', 'ASSIGNED') for i in range(bt.MAX_TRANSACTION_ACTIONS - 1)]   # 1 + 99 = 100
    env.seed('L2', jobs=jobs)
    calls = []
    real = env.table.meta.client.transact_write_items

    def spy(**kw):
        calls.append(len(kw['TransactItems']))
        return real(**kw)

    with patch.object(env.table.meta.client, 'transact_write_items', side_effect=spy):
        res = env.act(path, 'L2', 'CANCELLED')
    assert res['statusCode'] == 200 and calls == [100]
    assert all(env.job(j, 'L2')['status'] == 'CANCELLED' for j, _ in jobs)


@pytest.mark.parametrize('path', PATHS)
def test_aggregate_size_limit_is_enforced_before_any_write(env, path, monkeypatch):
    env.seed('L3', jobs=[('a', 'ASSIGNED'), ('b', 'ASSIGNED')])
    monkeypatch.setattr(bt, 'TRANSACTION_BYTES_BUDGET', 200)
    before = snapshot(env, 'L3', ['a', 'b'])
    assert refused_code(path, env.act(path, 'L3', 'CANCELLED')) == bt.CODE_TOO_LARGE
    assert_unchanged(env, 'L3', before, path)


# --- follow-ups, recovery and repeats ----------------------------------------------------------------

def _cycle_keys(env):
    return [c.args[1]['cancellation_request_id'] for p in PATHS for c in notices(env, p)]


@pytest.mark.parametrize('first_path', PATHS)
@pytest.mark.parametrize('recovery_path', PATHS)
def test_interrupted_calendar_cleanup_is_recovered_by_a_repeat_on_either_path(env, first_path, recovery_path):
    env.seed('r1', jobs=[('a', 'ASSIGNED', {'google_event_id': 'evt-a'})])
    env.side.gcal.return_value = (False, False, 'timeout')
    assert env.act(first_path, 'r1', 'CANCELLED')['statusCode'] == 200
    parent = env.req('r1')
    assert parent['status'] == 'CANCELLED' and env.job('a', 'r1')['google_event_id'] == 'evt-a'
    assert [f['code'] for f in parent['sync_failures']] == ['CALENDAR_CLEANUP_FAILED']
    key = f"direct-{parent['direct_cancellation_id']}"
    assert _cycle_keys(env) == [key]
    env.side.gcal.reset_mock(); env.side.gcal.return_value = (True, False, None)
    env.side.rv_audit.reset_mock(); env.side.ah_audit.reset_mock()
    res = env.act(recovery_path, 'r1', 'CANCELLED')
    if recovery_path == 'review':
        assert res['statusCode'] == 200 and body(res)['idempotent_replay'] is True
    else:
        assert body(res)['failures'][0]['code'] == 'ALREADY_CANCELLED'
    assert deleted(env) == ['evt-a'] and 'google_event_id' not in env.job('a', 'r1')   # repaired once
    env.side.rv_audit.assert_not_called(); env.side.ah_audit.assert_not_called()       # no second audit
    after = env.req('r1')
    assert after['status'] == 'CANCELLED' and after['direct_cancellation_id'] == parent['direct_cancellation_id']
    assert len(after['audit_log']) == len(parent['audit_log'])                         # no second decision
    assert set(_cycle_keys(env)) == {key}          # any recovery notice carries the same claim key


@pytest.mark.parametrize('path', PATHS)
def test_failed_notification_is_retried_by_a_repeat_with_the_same_claim_key(env, path):
    env.seed('r5', jobs=[('a', 'ASSIGNED')])
    m = env.side.rv_notify if path == 'review' else env.side.ah_notify
    m.return_value = {'success': False, 'message': 'down'}
    assert env.act(path, 'r5', 'CANCELLED')['statusCode'] == 200
    assert [f['code'] for f in env.req('r5')['sync_failures']] == ['NOTIFICATION_FAILED']
    m.return_value = {'success': True, 'message': 'sent'}
    env.act(path, 'r5', 'CANCELLED')
    keys = [c.args[1]['cancellation_request_id'] for c in notices(env, path)]
    assert len(keys) == 2 and len(set(keys)) == 1      # the real service sends once per recipient and key


@pytest.mark.parametrize('path', PATHS)
def test_process_interruption_right_after_commit_is_recovered_by_a_repeat(env, path):
    env.seed('r6', jobs=[('a', 'ASSIGNED', {'google_event_id': 'evt-a'})], parent_event='evt-p')
    with patch.object(bt, 'direct_cancel_followups', side_effect=RuntimeError('killed')):
        env.act(path, 'r6', 'CANCELLED')
    parent = env.req('r6')
    assert parent['status'] == 'CANCELLED' and env.job('a', 'r6')['status'] == 'CANCELLED'
    assert deleted(env) == [] and notices(env, path) == []        # no external effect happened yet
    env.act(path, 'r6', 'CANCELLED')                              # the repeat finishes the follow-ups
    assert sorted(deleted(env)) == ['evt-a', 'evt-p']
    assert [c.args[1]['cancellation_request_id'] for c in notices(env, path)] == [
        f"direct-{parent['direct_cancellation_id']}"]
    assert env.req('r6')['direct_cancellation_id'] == parent['direct_cancellation_id']


@pytest.mark.parametrize('path', PATHS)
def test_repeated_submission_changes_and_sends_nothing_new(env, path):
    env.seed('r2', jobs=[('a', 'ASSIGNED')])
    assert env.act(path, 'r2', 'CANCELLED')['statusCode'] == 200
    after = env.req('r2')
    env.side.rv_audit.reset_mock(); env.side.ah_audit.reset_mock()
    res = env.act(path, 'r2', 'CANCELLED')
    assert res['statusCode'] == 200
    state = env.req('r2')
    assert {k: v for k, v in state.items() if k != 'sync_failures'} == {
        k: v for k, v in after.items() if k != 'sync_failures'}
    env.side.rv_audit.assert_not_called(); env.side.ah_audit.assert_not_called()


def test_stale_booking_read_after_a_commit_is_a_repeat_not_a_second_cancellation_review(env):
    env.seed('s1', jobs=[('a', 'ASSIGNED', {'google_event_id': 'evt-a'})])
    stale = env.req('s1')
    assert env.act('review', 's1', 'CANCELLED')['statusCode'] == 200
    cancelled = env.req('s1')
    env.side.rv_audit.reset_mock()
    with patch.object(rv, 'get_item', side_effect=lambda pk, sk: dict(stale)):
        res = env.act('review', 's1', 'CANCELLED')
    assert res['statusCode'] == 200 and body(res)['idempotent_replay'] is True
    assert env.req('s1')['audit_log'] == cancelled['audit_log']
    env.side.rv_audit.assert_not_called()


def test_stale_booking_read_after_a_commit_is_a_repeat_not_a_second_cancellation_bulk(env):
    env.seed('s2', jobs=[('a', 'ASSIGNED')])
    stale = env.req('s2')
    assert env.act('bulk', 's2', 'CANCELLED')['statusCode'] == 200
    cancelled = env.req('s2')
    env.side.ah_audit.reset_mock()
    with patch.object(ah, '_resolve_admin_record',
                      side_effect=lambda *a, **k: (dict(stale), stale['PK'], stale['SK'])):
        res = env.act('bulk', 's2', 'CANCELLED')
    assert body(res)['failures'][0]['code'] == 'ALREADY_CANCELLED'
    assert env.req('s2')['audit_log'] == cancelled['audit_log']
    env.side.ah_audit.assert_not_called()


@pytest.mark.parametrize('path', PATHS)
def test_post_commit_calendar_cleanup_reads_visits_strongly(env, path):
    env.seed('s3', jobs=[('a', 'ASSIGNED', {'google_event_id': 'evt-a'}),
                         ('b', 'COMPLETED', {'completed_at': DONE, 'google_event_id': 'evt-b'})],
             parent_event='evt-p')
    real, calls = env.table.get_item, []

    def spy(*a, **k):
        calls.append(k)
        return real(*a, **k)

    with patch.object(env.table, 'get_item', side_effect=spy):
        assert env.act(path, 's3', 'CANCELLED')['statusCode'] == 200
    reads = [k for k in calls if k.get('Key', {}).get('PK', '').startswith('JOB#')]
    assert reads and all(k.get('ConsistentRead') is True for k in reads)
    assert deleted(env) == ['evt-a']          # completed visit's and the parent's event are kept


@pytest.mark.parametrize('path', PATHS)
def test_mixed_completed_and_cancelled_visits_keep_history_and_events(env, path):
    env.seed('m1', jobs=[('a', 'ASSIGNED', {'google_event_id': 'evt-a'}),
                         ('b', 'COMPLETED', {'completed_at': DONE, 'google_event_id': 'evt-b',
                                             'visit_notes': 'ok'}),
                         ('c', 'CANCELLED', {'google_event_id': 'evt-c'})], parent_event='evt-p')
    done = env.job('b', 'm1')
    assert env.act(path, 'm1', 'CANCELLED')['statusCode'] == 200
    assert env.job('b', 'm1') == done and env.job('a', 'm1')['status'] == 'CANCELLED'
    assert env.job('c', 'm1')['status'] == 'CANCELLED'
    assert sorted(deleted(env)) == ['evt-a', 'evt-c']
    assert env.req('m1')['google_event_id'] == 'evt-p'     # parent event kept beside a completed visit


@pytest.mark.parametrize('path', PATHS)
def test_reassignment_after_commit_never_redirects_the_notice(env, path):
    env.seed('n1', jobs=[('a', 'ASSIGNED', {'google_event_id': 'evt-a'})], worker_id='w1@example.test')

    def reassign_during_cleanup(*a, **k):
        p = env.req('n1')
        p['worker_id'] = 'w2@example.test'
        env.table.put_item(Item=p)
        return (True, False, None)

    env.side.gcal.side_effect = reassign_during_cleanup
    assert env.act(path, 'n1', 'CANCELLED')['statusCode'] == 200
    env.side.gcal.side_effect = None
    env.act(path, 'n1', 'CANCELLED')                      # recovery after the reassignment
    assert [c.args[1]['worker_id'] for c in notices(env, path)] == ['w1@example.test', 'w1@example.test']


def test_each_direct_cancellation_has_its_own_identity(env):
    env.seed('r3', jobs=[('a', 'ASSIGNED')])
    env.seed('r4', jobs=[('b', 'ASSIGNED')])
    env.act('bulk', 'r3', 'CANCELLED'); env.act('bulk', 'r4', 'CANCELLED')
    ids = {env.req('r3')['direct_cancellation_id'], env.req('r4')['direct_cancellation_id']}
    assert len(ids) == 2


# --- Back to Approved ----------------------------------------------------------------------------

@pytest.mark.parametrize('path', PATHS)
def test_back_to_approved_resets_open_visits_only(env, path):
    labels = {'worker_name': 'Sam', 'assigned_at': '2030-01-01T00:00:00+00:00',
              'assigned_to_email': 'w1', 'assigned_to_name': 'Sam'}
    env.seed('b1', jobs=[('a', 'ASSIGNED', dict({'google_event_id': 'evt-a'}, **labels)),
                         ('b', 'COMPLETED', dict({'completed_at': DONE}, **labels)),
                         ('c', 'CANCELLED')], **labels)
    done, cancelled = env.job('b', 'b1'), env.job('c', 'b1')
    res = env.act(path, 'b1', 'APPROVED')
    assert res['statusCode'] == 200
    a = env.job('a', 'b1')
    assert a['status'] == 'JOB_CREATED'
    assert not [k for k in bt.ASSIGNMENT_ATTRS if k in a]          # visit staff identity and labels cleared
    assert done['worker_id'] == 'w1' and done['worker_name'] == 'Sam' and done['assigned_to_name'] == 'Sam'
    assert a['google_event_id'] == 'evt-a'
    assert env.job('b', 'b1') == done                             # completed never touched
    assert env.job('c', 'b1') == cancelled                        # never resurrected
    parent = env.req('b1')
    assert parent['status'] == 'APPROVED'
    assert not [k for k in bt.ASSIGNMENT_ATTRS if k in parent]    # review and bulk now agree
    assert deleted(env) == []


@pytest.mark.parametrize('path', PATHS)
def test_back_to_approved_with_an_in_progress_visit_is_refused(env, path):
    env.seed('b2', jobs=[('a', 'ASSIGNED', {'started_at': STARTED}), ('b', 'ASSIGNED')])
    before = snapshot(env, 'b2', ['a', 'b'])
    assert refused_code(path, env.act(path, 'b2', 'APPROVED')) == bt.CODE_IN_PROGRESS
    assert_unchanged(env, 'b2', before, path)


@pytest.mark.parametrize('path', PATHS)
def test_back_to_approved_concurrent_start_writes_nothing(env, path):
    env.seed('b3', jobs=[('a', 'ASSIGNED'), ('b', 'ASSIGNED')])

    def start_b():
        j = env.job('b', 'b3'); j['started_at'] = STARTED; env.table.put_item(Item=j)

    with _race(env, start_b):
        res = env.act(path, 'b3', 'APPROVED')
    assert refused_code(path, res) == bt.CODE_STATE_CHANGED
    assert env.job('a', 'b3')['worker_id'] == 'w1' and env.job('a', 'b3')['status'] == 'ASSIGNED'
    assert env.req('b3')['status'] == 'ASSIGNED'


def test_reapproval_after_back_to_approved_creates_no_duplicate_visits(env):
    from handlers import job_handler as jh
    env.seed('b4', jobs=[('a', 'ASSIGNED'), ('b', 'COMPLETED', {'completed_at': DONE})])
    assert env.act('review', 'b4', 'APPROVED')['statusCode'] == 200
    before = sorted(i['PK'] for i in env.table.scan()['Items'] if i['PK'].startswith('JOB#'))
    with patch.object(jh, 'table', env.table):
        out = jh.handler({'request_id': 'b4', 'client_id': CLIENT, 'expected_company_id': TENANT}, None)
    after = sorted(i['PK'] for i in env.table.scan()['Items'] if i['PK'].startswith('JOB#'))
    assert after == before                                         # nothing created or resurrected
    assert out.get('status') == 'EXISTING_JOBS_SKIPPED' or 'error' in out
    assert env.job('b', 'b4')['status'] == 'COMPLETED'


# --- transaction shape -------------------------------------------------------------------------------

def test_transaction_rechecks_observed_state_inside_each_operand(env):
    env.seed('t1', jobs=[('a', 'ASSIGNED'), ('b', 'COMPLETED', {'completed_at': DONE}),
                         ('f', 'ASSIGNED', {'company_id': OTHER})])
    parent = env.req('t1')
    items, plan, direct_id = bt.prepare(env.table, parent, 't1', CLIENT, bt.CANCEL, 'CANCELLED',
                                        'owner@example.test', '2030-01-02T00:00:00+00:00', {'action': 'X'})
    assert plan['updates'] == ['a'] and plan['preserved'] == ['b'] and plan['foreign'] == ['f']
    assert len(items) == 2 and all('Update' in i for i in items)      # no ConditionCheck operands
    p, a = items[0]['Update'], items[1]['Update']
    assert '#stat = :obs_stat' in p['ConditionExpression'] and '#cid = :cid' in p['ConditionExpression']
    assert '#jids = :jids' in p['ConditionExpression'] and 'attribute_not_exists(#jid)' in p['ConditionExpression']
    for part in ('#stat = :obs', '#sat', '#cat', '#cid = :cid', 'attribute_exists(PK)', '#wid = :wid'):
        assert part in a['ConditionExpression']
    assert '#wid = :wid' in p['ConditionExpression']       # staff identity pinned on the booking too
    assert p['ExpressionAttributeValues'][':p0'] == direct_id or direct_id in p['ExpressionAttributeValues'].values()


# --- Back to Approved: staff identity, notices, job creation, duplicates -----------------------------

@pytest.mark.parametrize('path', PATHS)
@pytest.mark.parametrize('who', ['parent', 'visit'])
def test_back_to_approved_concurrent_reassignment_writes_nothing(env, path, who):
    env.seed('b5', jobs=[('a', 'ASSIGNED'), ('b', 'ASSIGNED')])

    def reassign():
        rec = env.req('b5') if who == 'parent' else env.job('b', 'b5')
        rec['worker_id'] = 'w2@example.test'
        env.table.put_item(Item=rec)

    with _race(env, reassign):
        res = env.act(path, 'b5', 'APPROVED')
    assert refused_code(path, res) == bt.CODE_STATE_CHANGED
    assert env.req('b5')['status'] == 'ASSIGNED'
    assert all(env.job(j, 'b5')['status'] == 'ASSIGNED' for j in ('a', 'b'))


@pytest.mark.parametrize('path, workflow', [('review', 'VISIT_BOOKING'), ('bulk', 'VISIT_BOOKING'),
                                            ('bulk', 'CUSTOMER_INTAKE')])
def test_back_to_approved_sends_no_customer_approval_email_and_no_job_invocation(env, path, workflow, monkeypatch):
    monkeypatch.setenv('JOB_FUNCTION_NAME', 'job-fn')
    env.seed('b6', jobs=[('a', 'ASSIGNED')], workflow_type=workflow)
    with patch.object(rv.boto3, 'client') as lam:
        res = env.act(path, 'b6', 'APPROVED')
    assert res['statusCode'] == 200 and env.req('b6')['status'] == 'APPROVED'
    assert env.side.rv_notify.call_args_list == [] and env.side.ah_notify.call_args_list == []
    lam.assert_not_called()


@pytest.mark.parametrize('path', PATHS)
def test_duplicate_back_to_approved_submission_changes_nothing(env, path):
    env.seed('b7', jobs=[('a', 'ASSIGNED'), ('c', 'CANCELLED')])
    assert env.act(path, 'b7', 'APPROVED')['statusCode'] == 200
    parent, a, c = env.req('b7'), env.job('a', 'b7'), env.job('c', 'b7')
    env.side.rv_notify.reset_mock(); env.side.ah_notify.reset_mock()
    env.side.rv_audit.reset_mock(); env.side.ah_audit.reset_mock()
    env.act(path, 'b7', 'APPROVED')
    assert env.req('b7') == parent and env.job('a', 'b7') == a and env.job('c', 'b7') == c
    assert env.job('c', 'b7')['status'] == 'CANCELLED'            # never resurrected
    assert env.side.rv_notify.call_args_list == [] and env.side.ah_notify.call_args_list == []
    env.side.rv_audit.assert_not_called(); env.side.ah_audit.assert_not_called()


def test_review_cancellation_request_landing_between_plan_and_commit_keeps_its_contract(env):
    env.seed('k1', jobs=[('a', 'ASSIGNED')])

    def request_cancellation():
        p = env.req('k1'); p['status'] = 'CANCELLATION_REQUESTED'; env.table.put_item(Item=p)

    with _race(env, request_cancellation):
        res = env.act('review', 'k1', 'CANCELLED')
    assert res['statusCode'] == 409
    assert body(res)['code'] == rv.CODE_CANCELLATION_TRANSITION_NOT_ALLOWED
    assert env.req('k1')['status'] == 'CANCELLATION_REQUESTED'
    assert env.job('a', 'k1')['status'] == 'ASSIGNED'


@pytest.mark.parametrize('path', PATHS)
def test_stale_caller_copy_uses_the_fresh_booking_and_its_current_staff(env, path):
    """The caller's eventually consistent copy may predate a reassignment; the plan uses the
    strongly consistent booking, so the cancellation commits and its notice goes to the
    current assignee (not the stale one)."""
    env.seed('k2', jobs=[('a', 'ASSIGNED')], worker_id='old@example.test')
    stale = env.req('k2')
    p = env.req('k2'); p['worker_id'] = 'new@example.test'; env.table.put_item(Item=p)
    if path == 'review':
        ctx = patch.object(rv, 'get_item', side_effect=lambda pk, sk: dict(stale))
    else:
        ctx = patch.object(ah, '_resolve_admin_record',
                           side_effect=lambda *a, **k: (dict(stale), stale['PK'], stale['SK']))
    with ctx:
        res = env.act(path, 'k2', 'CANCELLED')
    assert res['statusCode'] == 200 and env.req('k2')['status'] == 'CANCELLED'
    assert env.req('k2')['direct_cancellation_worker_id'] == 'new@example.test'
    assert [c.args[1]['worker_id'] for c in notices(env, path)] == ['new@example.test']
