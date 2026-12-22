"""B3/B4: unfinished visits older than the Today carry-over window stay discoverable.

Pinned clock (shared fixture): 2027-01-20 12:00 business-local, so "today" is 2027-01-20 and
the Today list carries started visits dated 2027-01-18 and 2027-01-19.
"""
import json
import os
import sys
from datetime import date, timedelta
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'backend'))
sys.path.insert(0, os.path.dirname(__file__))

from common import visit_reads as vr  # noqa: E402
from test_b3_visit_reads import env, TENANT, OTHER, SAM, ALEX  # noqa: E402,F401

TODAY = date(2027, 1, 20)


def started(days_ago, **extra):
    d = TODAY - timedelta(days=days_ago)
    return d.isoformat(), dict({'started_at': f'{d.isoformat()}T14:00:00Z'}, **extra)


def staff(env, scope='today', email=SAM, **params):
    code, body = env.get('/admin/requests', dict({'view': 'visits', 'scope': scope}, **params),
                         role='staff', email=email)
    assert code == 200, body
    return body


def admin(env, queue, **params):
    code, body = env.get('/admin/requests', dict({'view': 'visits', 'queue': queue}, **params))
    assert code == 200, body
    return body


def counts(env):
    code, body = env.get('/admin/requests', {'view': 'visit_counts'})
    assert code == 200, body
    return body['counts']


@pytest.mark.parametrize('days_ago', [3, 7, 30])
def test_old_unfinished_visit_is_discoverable_by_staff_and_owner(env, days_ago):
    d, extra = started(days_ago)
    env.booking('od', jobs=[('late', 'ASSIGNED', d, extra)])

    today = staff(env)
    assert today['visits'] == []                                         # not on today's schedule
    assert today['overdue_in_progress'] == {'count': 1, 'exact': True}   # but flagged

    over = staff(env, scope='overdue')
    assert over['complete'] is True and [v['job_id'] for v in over['visits']] == ['late']
    row = over['visits'][0]
    assert row['category'] == 'OVERDUE' and row['execution']['state'] == 'IN_PROGRESS'
    assert row['actions']['can_complete'] is True                        # staff can still finish it
    assert over['from'] is None and over['to'] == '2027-01-17'

    other = staff(env, scope='overdue', email=ALEX)
    assert other['visits'] == []
    assert staff(env, email=ALEX)['overdue_in_progress'] == {'count': 0, 'exact': True}

    owner = admin(env, 'overdue_in_progress')
    assert [v['job_id'] for v in owner['visits']] == ['late']
    assert counts(env)['overdue_in_progress'] == {'count': 1, 'exact': True}
    assert admin(env, 'in_progress')['visits'] == []                     # disjoint from the window queue


@pytest.mark.parametrize('days_ago', [1, 2])
def test_recent_unfinished_visit_is_carried_on_today_not_overdue(env, days_ago):
    d, extra = started(days_ago)
    env.booking('cr', jobs=[('carry', 'ASSIGNED', d, extra)])
    today = staff(env)
    assert [(v['job_id'], v['category']) for v in today['visits']] == [('carry', 'ONGOING')]
    assert today['overdue_in_progress'] == {'count': 0, 'exact': True}
    assert staff(env, scope='overdue')['visits'] == []
    # The owner in_progress queue now defaults to the same carry-over window.
    assert [v['job_id'] for v in admin(env, 'in_progress')['visits']] == ['carry']
    assert admin(env, 'overdue_in_progress')['visits'] == []
    c = counts(env)
    assert c['in_progress'] == {'count': 1, 'exact': True}
    assert c['overdue_in_progress'] == {'count': 0, 'exact': True}


def test_the_four_kinds_of_staff_rows_are_distinct(env):
    od, oextra = started(7)
    env.booking('mix', jobs=[
        ('sched', 'ASSIGNED', '2027-01-20'),
        ('ongoing', 'ASSIGNED', *started(1)),
        ('overdue', 'ASSIGNED', od, oextra),
        ('done', 'COMPLETED', '2027-01-18', {'completed_at': '2027-01-18T17:00:00Z'}),
    ])
    today = staff(env)
    assert {v['job_id']: v['category'] for v in today['visits']} == {'sched': 'TODAY', 'ongoing': 'ONGOING'}
    over = staff(env, scope='overdue')
    assert {v['job_id']: v['category'] for v in over['visits']} == {'overdue': 'OVERDUE'}
    hist = staff(env, scope='history')
    assert {v['job_id']: v['category'] for v in hist['visits']} == {'done': 'HISTORY'}


def test_overdue_rows_are_oldest_first_and_paginate(env):
    jobs = [(f'o{n}', 'ASSIGNED', *started(n)) for n in (30, 3, 7, 12)]
    env.booking('pg', jobs=jobs)
    first = staff(env, scope='overdue', limit='2')
    assert [v['job_id'] for v in first['visits']] == ['o30', 'o12']
    second = staff(env, scope='overdue', limit='2', cursor=first['next_cursor'])
    assert [v['job_id'] for v in second['visits']] == ['o7', 'o3'] and second['next_cursor'] is None


def test_completing_or_cancelling_removes_it_from_overdue(env):
    d, extra = started(7)
    env.booking('fin', jobs=[('a', 'ASSIGNED', d, dict(extra, completed_at='2027-01-20T15:00:00Z')),
                             ('b', 'CANCELLED', d, extra)])
    assert staff(env, scope='overdue')['visits'] == []
    assert staff(env)['overdue_in_progress']['count'] == 0
    assert counts(env)['overdue_in_progress']['count'] == 0


def test_overdue_is_tenant_scoped(env):
    d, extra = started(7)
    env.booking('xt', company=OTHER, jobs=[('foreign', 'ASSIGNED', d, extra)])
    assert staff(env, scope='overdue')['visits'] == []
    assert staff(env)['overdue_in_progress']['count'] == 0
    assert admin(env, 'overdue_in_progress')['visits'] == []
    assert counts(env)['overdue_in_progress']['count'] == 0


def test_stale_index_reassignment_is_not_shown_or_counted(env):
    d, extra = started(7)
    env.booking('st', jobs=[('v', 'ASSIGNED', d, dict(extra, worker_id=ALEX, worker_name='Alex',
                                                         visit_notes='gate 4321'))])
    rq = env.table.query

    def q(**kw):                                   # index still says Sam owns it
        out = rq(**kw)
        out['Items'] = [dict(i, worker_id=SAM) if i.get('PK') == 'JOB#v' else i for i in out['Items']]
        return out

    with patch.object(env.table, 'query', side_effect=q):
        over = staff(env, scope='overdue')
        today = staff(env)
    assert over['visits'] == [] and 'gate 4321' not in json.dumps(over)
    assert today['overdue_in_progress'] == {'count': 0, 'exact': True}


def test_overdue_reads_stay_inside_the_request_budget(env, monkeypatch):
    jobs = [(f'v{i}', 'ASSIGNED', *started(10)) for i in range(30)]
    env.booking('bud', jobs=jobs)
    monkeypatch.setattr(vr, 'QUERY_PAGE_LIMIT', 5)
    monkeypatch.setattr(vr, 'MAX_QUERY_CALLS', 3)
    body = staff(env, scope='overdue')
    assert body['complete'] is False and body['visits'] == [] and body['reason'] == 'READ_LIMIT_REACHED'
    owner = admin(env, 'overdue_in_progress')
    assert owner['complete'] is False and owner['visits'] == []
    c = counts(env)['overdue_in_progress']
    assert c['count'] is None and c['exact'] is False                    # unknown, never zero


def test_today_indicator_is_unknown_not_zero_when_get_budget_runs_out(env, monkeypatch):
    d, extra = started(7)
    env.booking('ind', jobs=[('sched', 'ASSIGNED', '2027-01-20'), ('old', 'ASSIGNED', d, extra)])
    monkeypatch.setattr(vr, 'MAX_GET_ITEMS', 2)            # row re-read + parent read for the Today page
    today = staff(env)
    assert today['complete'] is True and [v['job_id'] for v in today['visits']] == ['sched']
    assert today['overdue_in_progress'] == {'count': None, 'exact': False, 'reason': 'GET_LIMIT_REACHED'}
    assert today['work']['get_items'] <= 2


def test_unknown_scope_lists_overdue_in_the_error(env):
    code, body = env.get('/admin/requests', {'view': 'visits', 'scope': 'nope'}, role='staff', email=SAM)
    assert code == 400 and 'overdue' in body['error']
