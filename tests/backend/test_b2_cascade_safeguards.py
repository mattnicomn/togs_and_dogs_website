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
                                    'new_link'])
def test_concurrent_change_between_plan_and_commit_writes_nothing(env, path, change):
    env.seed('c5', jobs=[('a', 'ASSIGNED', {'google_event_id': 'evt-a'}), ('b', 'ASSIGNED')])

    def mutate():
        if change == 'child_tenant':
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

@pytest.mark.parametrize('first_path', PATHS)
def test_interrupted_calendar_cleanup_is_recovered_by_a_repeat_without_a_second_notice(env, first_path):
    env.seed('r1', jobs=[('a', 'ASSIGNED', {'google_event_id': 'evt-a'})])
    env.side.gcal.return_value = (False, False, 'timeout')
    assert env.act(first_path, 'r1', 'CANCELLED')['statusCode'] == 200
    parent = env.req('r1')
    assert parent['status'] == 'CANCELLED' and env.job('a', 'r1')['google_event_id'] == 'evt-a'
    assert [f['code'] for f in parent['sync_failures']] == ['CALENDAR_CLEANUP_FAILED']
    sent_before = len(notices(env, first_path))
    env.side.gcal.reset_mock(); env.side.gcal.return_value = (True, False, None)
    env.side.ah_audit.reset_mock()
    res = env.act('bulk', 'r1', 'CANCELLED')                         # recovery = bulk repeat
    assert body(res)['failures'][0]['code'] == 'ALREADY_CANCELLED'
    assert deleted(env) == ['evt-a'] and 'google_event_id' not in env.job('a', 'r1')
    assert len(notices(env, 'bulk')) == (0 if first_path == 'review' else sent_before)
    env.side.ah_audit.assert_not_called()
    assert env.req('r1')['direct_cancellation_id'] == parent['direct_cancellation_id']


def test_review_repeat_cancel_is_rejected_before_any_write(env):
    env.seed('r2', jobs=[('a', 'ASSIGNED')])
    assert env.act('review', 'r2', 'CANCELLED')['statusCode'] == 200
    after = env.req('r2'); env.side.rv_notify.reset_mock(); env.side.rv_audit.reset_mock()
    res = env.act('review', 'r2', 'CANCELLED')
    assert res['statusCode'] == 409 and body(res)['code'] == bt.CODE_ALREADY_CANCELLED
    assert env.req('r2') == after
    env.side.rv_notify.assert_not_called(); env.side.rv_audit.assert_not_called()


def test_each_direct_cancellation_has_its_own_identity(env):
    env.seed('r3', jobs=[('a', 'ASSIGNED')])
    env.seed('r4', jobs=[('b', 'ASSIGNED')])
    env.act('bulk', 'r3', 'CANCELLED'); env.act('bulk', 'r4', 'CANCELLED')
    ids = {env.req('r3')['direct_cancellation_id'], env.req('r4')['direct_cancellation_id']}
    assert len(ids) == 2


# --- Back to Approved ----------------------------------------------------------------------------

@pytest.mark.parametrize('path', PATHS)
def test_back_to_approved_resets_open_visits_only(env, path):
    env.seed('b1', jobs=[('a', 'ASSIGNED', {'google_event_id': 'evt-a'}),
                         ('b', 'COMPLETED', {'completed_at': DONE}),
                         ('c', 'CANCELLED')])
    done, cancelled = env.job('b', 'b1'), env.job('c', 'b1')
    res = env.act(path, 'b1', 'APPROVED')
    assert res['statusCode'] == 200
    a = env.job('a', 'b1')
    assert a['status'] == 'JOB_CREATED' and 'worker_id' not in a and 'worker_name' not in a
    assert a['google_event_id'] == 'evt-a'
    assert env.job('b', 'b1') == done                             # completed never touched
    assert env.job('c', 'b1') == cancelled                        # never resurrected
    parent = env.req('b1')
    assert parent['status'] == 'APPROVED'
    assert ('worker_id' in parent) == (path == 'bulk')            # bulk keeps its parent behaviour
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
    for part in ('#stat = :obs', '#sat', '#cat', '#cid = :cid', 'attribute_exists(PK)'):
        assert part in a['ConditionExpression']
    assert p['ExpressionAttributeValues'][':p0'] == direct_id or direct_id in p['ExpressionAttributeValues'].values()
