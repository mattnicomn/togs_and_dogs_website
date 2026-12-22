"""B3/B4 read contract hardening: overnight Today, staff history, outstanding cancellation
requests, request-level read budget, and authoritative staff verification against stale index rows.
Shares the moto fixture of test_b3_visit_reads.
"""
import json
import math
import os
import sys
from datetime import date, time, timedelta
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'backend'))
sys.path.insert(0, os.path.dirname(__file__))

from common import visit_execution as vx  # noqa: E402
from common import visit_reads as vr  # noqa: E402
from test_b3_visit_reads import env, vr_drop, all_pages, TENANT, OTHER, SAM, ALEX  # noqa: E402,F401

OVERNIGHT = {'service_type': 'OVERNIGHT', 'occurrence_schedule_mode': 'fixed',
             'canonical_schedule_mode': 'fixed', 'canonical_fixed_start_time': '21:00',
             'canonical_fixed_end_time': '07:00', 'canonical_crosses_midnight': True, 'window': None}


def at_local(d, hh, mm=0):
    return vx.local_to_utc(d, time(hh, mm))


def staff(env, scope='today', email=SAM, **params):
    code, body = env.get('/admin/requests', dict({'view': 'visits', 'scope': scope}, **params),
                         role='staff', email=email)
    assert code == 200, body
    return body


# --- 1. overnight Today -------------------------------------------------------------------------------

@pytest.mark.parametrize('night', [date(2027, 2, 10), date(2027, 3, 13), date(2027, 11, 6)])  # normal, DST on, DST off
@pytest.mark.parametrize('moment, started, visible, can_start', [
    ('before_midnight', False, True, True),
    ('midnight', False, True, True),
    ('after_midnight', False, True, True),
    ('after_end', False, False, None),
    ('started_after_end', True, True, False),
])
def test_overnight_visit_stays_on_today_through_its_window(env, night, moment, started, visible, can_start):
    extra = dict(OVERNIGHT)
    if started:
        extra['started_at'] = vx._iso(at_local(night, 21, 5))
    env.booking('o1', jobs=[('ov', 'ASSIGNED', night.isoformat(), extra)])
    nxt = night + timedelta(days=1)
    now = {'before_midnight': at_local(night, 23, 0), 'midnight': at_local(nxt, 0, 0),
           'after_midnight': at_local(nxt, 3, 0), 'after_end': at_local(nxt, 7, 30),
           'started_after_end': at_local(nxt, 9, 0)}[moment]
    with patch('common.visit_execution.utc_now', return_value=now):
        body = staff(env)
        other = staff(env, email=ALEX)
    ids = [v['job_id'] for v in body['visits']]
    assert ids == (['ov'] if visible else [])
    assert other['visits'] == []                                  # never another staff member's
    if visible:
        acts = body['visits'][0]['actions']
        assert acts['can_start'] is can_start
        if started:
            assert acts['can_complete'] is True


def test_dst_overnight_window_ends_at_local_seven(env):
    # 2027-03-13 21:00 EST -> 2027-03-14 07:00 EDT: the window end instant is 11:00Z.
    env.booking('o2', jobs=[('ov', 'ASSIGNED', '2027-03-13', dict(OVERNIGHT))])
    with patch('common.visit_execution.utc_now', return_value=at_local(date(2027, 3, 14), 6, 59)):
        assert [v['job_id'] for v in staff(env)['visits']] == ['ov']
    with patch('common.visit_execution.utc_now', return_value=at_local(date(2027, 3, 14), 7, 1)):
        assert staff(env)['visits'] == []


def test_today_has_no_duplicate_rows_for_tonight_and_last_night(env):
    d = date(2027, 2, 11)
    env.booking('o3', jobs=[('last', 'ASSIGNED', (d - timedelta(days=1)).isoformat(), dict(OVERNIGHT)),
                            ('tonight', 'ASSIGNED', d.isoformat(), dict(OVERNIGHT)),
                            ('walk', 'ASSIGNED', d.isoformat())])
    with patch('common.visit_execution.utc_now', return_value=at_local(d, 1, 0)):
        ids = [v['job_id'] for v in staff(env)['visits']]
    assert ids == ['last', 'walk', 'tonight'] and len(set(ids)) == 3


# --- 2. staff history --------------------------------------------------------------------------------

def test_history_finds_outcomes_of_future_dated_visits(env):
    # Pinned clock (fixture): 2027-01-20 12:00 EST.
    env.booking('h1', jobs=[
        ('early', 'COMPLETED', '2027-02-10', {'completed_at': '2027-01-20T14:00:00Z'}),     # legacy early completion
        ('cfut', 'CANCELLED', '2027-02-15', {'updated_at': '2027-01-20T13:00:00Z'}),        # future, cancelled today
        ('done', 'COMPLETED', '2027-01-18', {'completed_at': '2027-01-18T17:00:00Z'}),
        ('canc', 'CANCELLED', '2027-01-19'),
        ('open', 'ASSIGNED', '2027-02-11'),
    ])
    hist = staff(env, scope='history')
    assert [v['job_id'] for v in hist['visits']] == ['done', 'canc', 'early', 'cfut']   # by visit date
    up = staff(env, scope='upcoming', to='2027-02-20')
    assert [v['job_id'] for v in up['visits']] == ['open']                            # no cancelled rows


def test_history_of_a_multi_day_booking_with_mixed_outcomes(env):
    env.booking('h2', jobs=[('d1', 'COMPLETED', '2027-01-15', {'completed_at': '2027-01-15T17:00:00Z'}),
                            ('d2', 'CANCELLED', '2027-01-16'), ('d3', 'COMPLETED', '2027-01-17',
                                                                {'completed_at': '2027-01-17T17:00:00Z'})])
    hist = staff(env, scope='history')
    assert [(v['job_id'], v['execution']['state']) for v in hist['visits']] == [
        ('d1', 'COMPLETED'), ('d2', 'CANCELLED'), ('d3', 'COMPLETED')]
    assert {v['request_id'] for v in hist['visits']} == {'h2'}


# --- 3. outstanding cancellation requests --------------------------------------------------------------

def _requests(env, **params):
    code, body = env.get('/admin/requests', dict({'view': 'cancellation_requests'}, **params))
    assert code == 200, body
    return body


def test_every_outstanding_request_is_listed_once_including_no_active_visits(env):
    env.booking('q1', status='CANCELLATION_REQUESTED', cancellation_requested_at='2027-01-19T10:00:00Z',
                jobs=[('a', 'ASSIGNED', '2027-01-21'), ('b', 'ASSIGNED', '2027-01-22'),
                      ('c', 'ASSIGNED', '2027-01-23')])
    env.booking('q2', status='CANCELLATION_REQUESTED', cancellation_requested_at='2027-01-18T10:00:00Z',
                jobs=[('d', 'COMPLETED', '2027-01-19', {'completed_at': '2027-01-19T17:00:00Z'})])
    env.booking('q3', status='CANCELLATION_REQUESTED', cancellation_requested_at='2027-01-17T10:00:00Z',
                job_ids=vr_drop)                                                 # legacy parent-only
    env.booking('q4', status='CANCELLATION_REQUESTED', cancellation_requested_at='2027-01-16T10:00:00Z',
                job_ids=['ghost'])                                               # unverifiable links
    env.booking('q5', status='CANCELLATION_REQUESTED', cancellation_requested_at='2027-01-15T10:00:00Z',
                jobs=[('e', 'COMPLETED', '2027-01-14', {'completed_at': '2027-01-14T17:00:00Z'}),
                      ('f', 'ASSIGNED', '2027-01-25')])                         # mixed
    env.booking('qx', status='CANCELLATION_REQUESTED', company=OTHER, jobs=[('o', 'ASSIGNED', '2027-01-21')])
    body = _requests(env)
    rows = {r['request_id']: r for r in body['requests']}
    assert [r['request_id'] for r in body['requests']] == ['q5', 'q4', 'q3', 'q2', 'q1']   # oldest first
    assert body['total_outstanding'] == 5 and body['complete'] is True
    assert len(rows['q1']['affected_visits']) == 3                               # one decision, three visits
    assert rows['q2']['attention'] == ['NO_ACTIVE_VISITS_REMAIN'] and rows['q2']['affected_visits'] == []
    assert rows['q3']['attention'] == ['NO_LINKED_VISITS']
    assert rows['q4']['attention'] == ['VISIT_LINKS_UNVERIFIABLE']
    assert [v['job_id'] for v in rows['q5']['affected_visits']] == ['f']
    _, counts = env.get('/admin/requests', {'view': 'visit_counts', 'from': '2027-01-14', 'to': '2027-01-31'})
    assert counts['counts']['cancellation_requests'] == {'count': 5, 'exact': True}
    assert counts['counts']['cancellation_pending_visits']['count'] is None      # q4 is unverifiable


def test_request_list_paginates_and_drops_a_request_decided_since_indexing(env):
    for i in range(5):
        env.booking(f'p{i}', status='CANCELLATION_REQUESTED',
                    cancellation_requested_at=f'2027-01-1{i}T10:00:00Z', jobs=[(f'j{i}', 'ASSIGNED', '2027-01-25')])
    first = _requests(env, limit='2')
    assert [r['request_id'] for r in first['requests']] == ['p0', 'p1']
    real = env.table.get_item

    def decided(*a, **k):                     # the index still lists p2, the record is decided
        out = real(*a, **k)
        if k.get('Key', {}).get('PK') == 'REQ#p2' and out.get('Item'):
            out['Item']['status'] = 'CANCELLED'
        return out

    with patch.object(env.table, 'get_item', side_effect=decided):
        second = _requests(env, limit='2', cursor=first['next_cursor'])
    assert [r['request_id'] for r in second['requests']] == ['p3']
    third = _requests(env, limit='2', cursor=second['next_cursor'])
    assert [r['request_id'] for r in third['requests']] == ['p4'] and third['next_cursor'] is None


def test_staff_cannot_list_cancellation_requests(env):
    assert env.get('/admin/requests', {'view': 'cancellation_requests'}, role='staff', email=SAM)[0] == 403


# --- 4. request-level read budget ----------------------------------------------------------------------

def _big(env, n_per_status=250):
    for status, day in (('ASSIGNED', '2027-01-21'), ('COMPLETED', '2027-01-19'), ('CANCELLED', '2027-01-22')):
        jobs = [(f'{status[:2]}{i}', status, day,
                 {'completed_at': '2027-01-19T17:00:00Z'} if status == 'COMPLETED' else {}) for i in range(n_per_status)]
        env.booking(f'big-{status}', jobs=jobs)
        env.booking(f'oth-{status}', company=OTHER, jobs=[(f'x{status[:2]}{i}', status, day) for i in range(50)])


def _spy(env):
    calls = {'query': [], 'get': 0}
    rq, rg = env.table.query, env.table.get_item

    def q(**kw):
        calls['query'].append((kw['KeyConditionExpression'].get_expression()['values'][1],
                               json.dumps(kw.get('ExclusiveStartKey'), sort_keys=True, default=str)))
        return rq(**kw)

    def g(**kw):
        calls['get'] += 1
        return rg(**kw)
    return calls, patch.object(env.table, 'query', side_effect=q), patch.object(env.table, 'get_item', side_effect=g)


def test_counts_read_each_status_partition_once_within_one_budget(env, monkeypatch):
    monkeypatch.setattr(vr, 'QUERY_PAGE_LIMIT', 100)
    _big(env)
    calls, pq, pg = _spy(env)
    with pq, pg:
        _, body = env.get('/admin/requests', {'view': 'visit_counts', 'from': '2027-01-14', 'to': '2027-01-31'})
    assert body['counts']['assigned'] == {'count': 250, 'exact': True}
    assert body['counts']['completed'] == {'count': 250, 'exact': True}
    assert body['counts']['cancelled'] == {'count': 250, 'exact': True}
    assert len(calls['query']) == len(set(calls['query']))                       # no repeated status page
    per_status = {}
    for status, _ in calls['query']:
        per_status[status] = per_status.get(status, 0) + 1
    # Each status page is read once; ASSIGNED is shared by assigned/in_progress/completed.
    assert per_status['ASSIGNED'] == math.ceil(300 / 100) + 1 or per_status['ASSIGNED'] <= math.ceil(301 / 100) + 1
    assert body['work']['query_calls'] == len(calls['query']) <= vr.MAX_QUERY_CALLS
    assert body['work']['get_items'] == calls['get'] == 0                        # counts never hydrate


def test_counts_report_unknown_when_the_request_budget_runs_out(env, monkeypatch):
    monkeypatch.setattr(vr, 'QUERY_PAGE_LIMIT', 50)
    monkeypatch.setattr(vr, 'MAX_QUERY_CALLS', 8)
    _big(env)
    _, body = env.get('/admin/requests', {'view': 'visit_counts', 'from': '2027-01-14', 'to': '2027-01-31'})
    unknown = [q for q, c in body['counts'].items() if c['count'] is None]
    assert unknown and all(body['counts'][q]['exact'] is False for q in unknown)
    assert all(c['count'] != 0 or c['exact'] for c in body['counts'].values())   # never an unknown zero
    assert body['work']['query_calls'] <= 8


def test_list_page_hydration_is_bounded_and_counted(env, monkeypatch):
    monkeypatch.setattr(vr, 'QUERY_PAGE_LIMIT', 100)
    _big(env)
    calls, pq, pg = _spy(env)
    with pq, pg:
        rows, pages = all_pages(env, {'view': 'visits', 'queue': 'assigned', 'from': '2027-01-14',
                                      'to': '2027-01-31', 'limit': '100'})
    assert len(rows) == 250 and pages == 3 and len({r['job_id'] for r in rows}) == 250
    # Per page: one strong re-read per returned row plus one parent read (one booking).
    assert calls['get'] == 250 + 3


def test_get_budget_exhaustion_is_incomplete_not_partial(env, monkeypatch):
    monkeypatch.setattr(vr, 'MAX_GET_ITEMS', 5)
    env.booking('g1', jobs=[(f'j{i}', 'ASSIGNED', '2027-01-21') for i in range(10)])
    _, body = env.get('/admin/requests', {'view': 'visits', 'queue': 'assigned', 'limit': '10'})
    assert body['complete'] is False and body['reason'] == 'GET_LIMIT_REACHED' and body['visits'] == []


def test_items_evaluated_bound(env, monkeypatch):
    monkeypatch.setattr(vr, 'MAX_ITEMS_EVALUATED', 100)
    _big(env)
    _, body = env.get('/admin/requests', {'view': 'visits', 'queue': 'assigned', 'from': '2027-01-14',
                                          'to': '2027-01-31'})
    assert body['complete'] is False and body['reason'] == 'READ_LIMIT_REACHED'


# --- 5. authoritative staff verification -------------------------------------------------------------

def _stale_index(env, mutate):
    """Index rows reflect ``mutate`` (the stale view); the base table holds the truth."""
    rq = env.table.query

    def q(**kw):
        out = rq(**kw)
        out['Items'] = [mutate(dict(i)) for i in out['Items']]
        return out
    return patch.object(env.table, 'query', side_effect=q)


def _as_sam(item):
    if item.get('PK', '').startswith('JOB#'):
        item['worker_id'] = SAM
    return item


@pytest.mark.parametrize('truth', ['reassigned', 'unassigned', 'other_tenant', 'deleted'])
def test_stale_index_entries_never_reach_the_previous_worker(env, truth):
    over = {'reassigned': {'worker_id': ALEX, 'worker_name': 'Alex', 'visit_notes': 'gate 4321'},
            'unassigned': {'worker_id': vr_drop, 'worker_name': vr_drop, 'visit_notes': 'gate 4321'},
            'other_tenant': {'visit_notes': 'gate 4321'},
            'deleted': {'visit_notes': 'gate 4321'}}[truth]
    env.booking('s1', jobs=[('v', 'ASSIGNED', '2027-01-20', over)],
                company=OTHER if truth == 'other_tenant' else TENANT)
    if truth == 'deleted':
        item = env.table.get_item(Key={'PK': 'JOB#v', 'SK': 'REQ#s1'})['Item']
        env.table.delete_item(Key={'PK': 'JOB#v', 'SK': 'REQ#s1'})
        rq = env.table.query

        def q(**kw):
            out = rq(**kw)
            if kw['KeyConditionExpression'].get_expression()['values'][1] == 'ASSIGNED':
                out['Items'] = out['Items'] + [dict(item, worker_id=SAM)]
            return out
        ctx = patch.object(env.table, 'query', side_effect=q)
    elif truth == 'other_tenant':
        rq = env.table.query

        def q(**kw):
            out = rq(**kw)
            out['Items'] = [dict(i, worker_id=SAM, company_id=TENANT) if i.get('PK') == 'JOB#v' else i
                            for i in out['Items']]
            if not any(i.get('PK') == 'JOB#v' for i in out['Items']) and \
                    kw['KeyConditionExpression'].get_expression()['values'][1] == 'ASSIGNED':
                fresh = env.table.get_item(Key={'PK': 'JOB#v', 'SK': 'REQ#s1'})['Item']
                out['Items'].append(dict(fresh, worker_id=SAM, company_id=TENANT))
            return out
        ctx = patch.object(env.table, 'query', side_effect=q)
    else:
        ctx = _stale_index(env, _as_sam)
    with ctx:
        body = staff(env)
    assert body['visits'] == []
    assert 'gate 4321' not in json.dumps(body)


def test_unknown_worker_gets_nothing(env):
    env.booking('s2', jobs=[('v', 'ASSIGNED', '2027-01-20')])
    assert staff(env, email='nobody@example.test')['visits'] == []


def test_authorized_completed_history_and_own_notes(env):
    env.booking('s3', jobs=[('v', 'COMPLETED', '2027-01-19', {'completed_at': '2027-01-19T17:00:00Z',
                                                              'visit_notes': 'fed and walked'})])
    hist = staff(env, scope='history')
    assert [v['job_id'] for v in hist['visits']] == ['v']
    assert hist['visits'][0]['execution']['visit_notes'] == 'fed and walked'
    assert staff(env, scope='history', email=ALEX)['visits'] == []


def test_admin_rows_are_verified_against_the_base_table(env):
    env.booking('s4', jobs=[('v', 'ASSIGNED', '2027-01-21')])
    item = env.table.get_item(Key={'PK': 'JOB#v', 'SK': 'REQ#s4'})['Item']
    item.update(status='COMPLETED', completed_at='2027-01-20T16:00:00Z')
    env.table.put_item(Item=item)
    stale = dict(item, status='ASSIGNED')
    stale.pop('completed_at')
    rq = env.table.query

    def q(**kw):
        out = rq(**kw)
        if kw['KeyConditionExpression'].get_expression()['values'][1] == 'ASSIGNED':
            out['Items'] = [i for i in out['Items'] if i.get('PK') != 'JOB#v'] + [stale]
        return out

    with patch.object(env.table, 'query', side_effect=q):
        _, body = env.get('/admin/requests', {'view': 'visits', 'queue': 'assigned'})
    assert body['visits'] == []                                   # the base table says completed
