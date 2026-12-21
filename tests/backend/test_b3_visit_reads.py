"""B3/B4 visit-level read contract: queues, counts, staff schedule, booking summary, client visits.

Real admin handler on moto with the StatusIndex GSI. The clock is pinned so business dates are
deterministic.
"""
import base64
import json
import os
import sys
from datetime import datetime, timezone
from unittest.mock import patch

import boto3
import pytest
from moto import mock_aws

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'backend'))

from common import visit_reads as vr  # noqa: E402
from handlers.admin_handler import handler as admin_handler  # noqa: E402

TENANT = 'tog_and_dogs'
OTHER = 'test_tenant_alpha'
OWNER = 'owner@example.test'
SAM = 'sam@example.test'
ALEX = 'alex@example.test'
NOW = datetime(2027, 1, 20, 17, 0, tzinfo=timezone.utc)      # 12:00 EST, Wed 2027-01-20


def _event(path, params=None, role='owner', email=OWNER, company=TENANT, path_params=None):
    return {"httpMethod": "GET", "path": path, "pathParameters": path_params or {},
            "queryStringParameters": params or {}, "body": None,
            "requestContext": {"authorizer": {"claims": {"email": email, "custom:company_id": company,
                                                         "cognito:groups": role, "sub": "sub-1"}}}}


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv('TENANT_RESOLUTION_MODE', 'multi')
    with mock_aws():
        t = boto3.resource('dynamodb', region_name='us-east-1').create_table(
            TableName='b3',
            KeySchema=[{'AttributeName': 'PK', 'KeyType': 'HASH'}, {'AttributeName': 'SK', 'KeyType': 'RANGE'}],
            AttributeDefinitions=[{'AttributeName': k, 'AttributeType': 'S'}
                                  for k in ('PK', 'SK', 'status', 'created_at')],
            GlobalSecondaryIndexes=[{'IndexName': 'StatusIndex',
                                     'KeySchema': [{'AttributeName': 'status', 'KeyType': 'HASH'},
                                                   {'AttributeName': 'created_at', 'KeyType': 'RANGE'}],
                                     'Projection': {'ProjectionType': 'ALL'}}],
            BillingMode='PAY_PER_REQUEST')
        counter = {'n': 0}

        def booking(rid, status='ASSIGNED', jobs=(), company=TENANT, client='c1', **over):
            counter['n'] += 1
            item = {'PK': f'REQ#{rid}', 'SK': f'CLIENT#{client}', 'request_id': rid, 'client_id': client,
                    'company_id': company, 'status': status, 'entity_type': 'REQUEST',
                    'client_email': f'{client}@example.test', 'client_name': 'Pat', 'pet_names': 'Rex',
                    'service_type': 'WALK_20MIN', 'created_at': f'2026-12-01T00:00:{counter["n"]:02d}Z',
                    'job_ids': [j for j, *_ in jobs]}
            item.update(over)
            if company is None:
                item.pop('company_id')
            t.put_item(Item={k: v for k, v in item.items() if v is not vr_drop})
            for j, jstatus, day, *rest in jobs:
                visit(j, rid, jstatus, day, company=company, client=client, **(rest[0] if rest else {}))

        def visit(j, rid, status, day, company=TENANT, client='c1', window='MIDDAY', **over):
            counter['n'] += 1
            item = {'PK': f'JOB#{j}', 'SK': f'REQ#{rid}', 'job_id': j, 'request_id': rid, 'client_id': client,
                    'company_id': company, 'status': status, 'service_type': 'WALK_20MIN',
                    'occurrence_date': day, 'occurrence_window': window, 'entity_type': 'JOB',
                    'pet_name': 'Rex', 'client_name': 'Pat', 'worker_id': SAM, 'worker_name': 'Sam Sitter',
                    'created_at': over.pop('created_at', f'2026-12-02T00:{counter["n"] // 60:02d}:{counter["n"] % 60:02d}Z')}
            item.update(over)
            if company is None:
                item.pop('company_id')
            t.put_item(Item={k: v for k, v in item.items() if v is not vr_drop})

        def get(path, params=None, **kw):
            res = admin_handler(_event(path, params, **kw), None)
            return res['statusCode'], json.loads(res['body'])

        with patch('common.db.table', t), patch('handlers.admin_handler.table', t), \
                patch('common.entitlement.require_active_tenant', return_value=None), \
                patch('common.visit_execution.utc_now', return_value=NOW):
            yield type('Env', (), dict(table=t, booking=staticmethod(booking), visit=staticmethod(visit),
                                       get=staticmethod(get)))


vr_drop = object()


def all_pages(env, params, **kw):
    rows, cursor, pages = [], None, 0
    while True:
        p = dict(params, **({'cursor': cursor} if cursor else {}))
        code, body = env.get('/admin/requests', p, **kw)
        assert code == 200, body
        assert body['complete'] is True
        rows.extend(body['visits'])
        pages += 1
        cursor = body['next_cursor']
        if not cursor:
            return rows, pages


def keys(rows):
    return [(r['visit_date'], r['window']['start_at'], r['job_id']) for r in rows]


# --- ordering and pagination ------------------------------------------------------------------------------

def test_queue_is_globally_chronological_across_pages_with_ties_and_interleaved_tenants(env, monkeypatch):
    monkeypatch.setattr(vr, 'QUERY_PAGE_LIMIT', 1)            # forces many (often empty) filtered reads
    monkeypatch.setattr(vr, 'MAX_QUERY_CALLS', 400)
    monkeypatch.setattr(vr, 'MAX_GET_ITEMS', 4000)
    # Created in reverse date order, so index (created_at) order differs from visit order.
    env.booking('r1', jobs=[('j9', 'ASSIGNED', '2027-01-25'), ('j8', 'ASSIGNED', '2027-01-22', {'window': 'EVENING'}),
                            ('j7', 'ASSIGNED', '2027-01-22', {'window': 'MORNING'}),
                            ('j6', 'ASSIGNED', '2027-01-22'), ('j5', 'ASSIGNED', '2027-01-22'),
                            ('j4', 'ASSIGNED', '2027-01-21')])
    env.booking('x1', company=OTHER, jobs=[('o1', 'ASSIGNED', '2027-01-21'), ('o2', 'ASSIGNED', '2027-01-22')])
    env.booking('r2', jobs=[('j3', 'ASSIGNED', '2027-01-20'), ('j2', 'ASSIGNED', '2027-01-20')])
    rows, pages = all_pages(env, {'view': 'visits', 'queue': 'assigned', 'from': '2027-01-20',
                                  'to': '2027-01-31', 'limit': '2'})
    ids = [r['job_id'] for r in rows]
    assert ids == ['j2', 'j3', 'j4', 'j7', 'j5', 'j6', 'j8', 'j9']   # date, window start, job id
    assert len(ids) == len(set(ids)) and pages == 4
    assert not {'o1', 'o2'} & set(ids)


def test_status_change_during_pagination_never_skips_or_duplicates_unchanged_visits(env):
    env.booking('r1', jobs=[(f'j{i}', 'ASSIGNED', f'2027-01-2{i}') for i in range(1, 7)])
    code, p1 = env.get('/admin/requests', {'view': 'visits', 'queue': 'assigned', 'from': '2027-01-20',
                                           'to': '2027-01-31', 'limit': '2'})
    assert [r['job_id'] for r in p1['visits']] == ['j1', 'j2']
    item = env.table.get_item(Key={'PK': 'JOB#j4', 'SK': 'REQ#r1'})['Item']
    item.update(status='COMPLETED', completed_at='2027-01-20T16:00:00Z')
    env.table.put_item(Item=item)                                  # leaves the queue mid-pagination
    rest, _ = all_pages(env, {'view': 'visits', 'queue': 'assigned', 'from': '2027-01-20', 'to': '2027-01-31',
                              'limit': '2', 'cursor': p1['next_cursor']})
    assert [r['job_id'] for r in rest] == ['j3', 'j5', 'j6']


@pytest.mark.parametrize('cursor', ['garbage', 'e30', base64.urlsafe_b64encode(b'{"v":1,"f":"x","k":[]}').decode()])
def test_invalid_or_tampered_cursor_is_rejected(env, cursor):
    env.booking('r1', jobs=[('j1', 'ASSIGNED', '2027-01-21')])
    code, body = env.get('/admin/requests', {'view': 'visits', 'queue': 'assigned', 'cursor': cursor})
    assert code == 400 and body['code'] == 'INVALID_CURSOR'


def test_cursor_from_another_query_is_rejected(env):
    env.booking('r1', jobs=[(f'j{i}', 'ASSIGNED', '2027-01-21') for i in range(3)])
    _, p1 = env.get('/admin/requests', {'view': 'visits', 'queue': 'assigned', 'limit': '1'})
    code, body = env.get('/admin/requests', {'view': 'visits', 'queue': 'unassigned', 'limit': '1',
                                             'cursor': p1['next_cursor']})
    assert code == 400 and body['code'] == 'INVALID_CURSOR'
    code, body = env.get('/admin/requests', {'view': 'visits', 'queue': 'assigned', 'limit': '1',
                                             'cursor': p1['next_cursor']}, company=OTHER, email='o@example.test')
    assert code == 400                                            # never reveals another tenant's rows


def test_incomplete_read_returns_no_rows_and_unknown_counts(env, monkeypatch):
    env.booking('r1', jobs=[(f'j{i}', 'ASSIGNED', '2027-01-21') for i in range(5)])
    monkeypatch.setattr(vr, 'QUERY_PAGE_LIMIT', 1)
    monkeypatch.setattr(vr, 'MAX_QUERY_CALLS', 2)
    code, body = env.get('/admin/requests', {'view': 'visits', 'queue': 'assigned'})
    assert code == 200 and body['complete'] is False and body['visits'] == []
    assert body['reason'] == 'READ_LIMIT_REACHED' and body['next_cursor'] is None
    code, counts = env.get('/admin/requests', {'view': 'visit_counts'})
    assert counts['counts']['assigned'] == {'count': None, 'exact': False, 'reason': 'READ_LIMIT_REACHED'}


def test_match_limit_is_reported_as_incomplete(env, monkeypatch):
    env.booking('r1', jobs=[(f'j{i}', 'ASSIGNED', '2027-01-21') for i in range(4)])
    monkeypatch.setattr(vr, 'MAX_MATCHES', 2)
    code, body = env.get('/admin/requests', {'view': 'visits', 'queue': 'assigned'})
    assert body['complete'] is False and body['reason'] == 'MATCH_LIMIT_REACHED'


@pytest.mark.parametrize('params, code', [
    ({'from': '2027-01-01', 'to': '2027-03-31'}, 'RANGE_TOO_WIDE'),
    ({'from': '2027-02-01', 'to': '2027-01-01'}, 'INVALID_RANGE'),
    ({'from': '2027-13-01'}, 'INVALID_DATE'),
    ({'limit': '0'}, 'INVALID_LIMIT'),
    ({'queue': 'everything'}, 'INVALID_QUEUE'),
])
def test_invalid_parameters(env, params, code):
    status, body = env.get('/admin/requests', dict({'view': 'visits'}, **params))
    assert status == 400 and body['code'] == code


# --- queues, counts and states -----------------------------------------------------------------------------

def _mixed(env):
    env.booking('m1', jobs=[('a', 'ASSIGNED', '2027-01-20', {'started_at': '2027-01-20T16:00:00Z'}),
                            ('b', 'ASSIGNED', '2027-01-21'),
                            ('c', 'JOB_CREATED', '2027-01-22', {'worker_id': vr_drop, 'worker_name': vr_drop}),
                            ('d', 'COMPLETED', '2027-01-19', {'completed_at': '2027-01-19T18:00:00Z',
                                                              'visit_notes': 'gate code 1234'}),
                            ('e', 'CANCELLED', '2027-01-23')])
    env.booking('p1', status='CANCELLATION_REQUESTED', jobs=[('f', 'ASSIGNED', '2027-01-24')])


@pytest.mark.parametrize('queue, expected', [
    ('in_progress', ['a']), ('assigned', ['b', 'f']), ('unassigned', ['c']),
    ('completed', ['d']), ('cancelled', ['e']), ('cancellation_pending', ['f']),
])
def test_owner_queues_and_matching_counts(env, queue, expected):
    _mixed(env)
    rng = {'from': '2027-01-18', 'to': '2027-01-31'}
    rows, _ = all_pages(env, dict({'view': 'visits', 'queue': queue}, **rng))
    assert [r['job_id'] for r in rows] == expected
    _, counts = env.get('/admin/requests', dict({'view': 'visit_counts'}, **rng))
    key = 'cancellation_pending_visits' if queue == 'cancellation_pending' else queue
    assert counts['counts'][key] == {'count': len(expected), 'exact': True}


def test_pending_cancellation_visibility_on_visit_rows(env):
    _mixed(env)
    rows, _ = all_pages(env, {'view': 'visits', 'queue': 'assigned', 'from': '2027-01-18', 'to': '2027-01-31'})
    by_id = {r['job_id']: r for r in rows}
    assert by_id['f']['parent'] == {'status': 'CANCELLATION_REQUESTED', 'cancellation_pending': True, 'known': True}
    assert by_id['b']['parent']['cancellation_pending'] is False
    assert by_id['f']['execution']['state'] == 'NOT_STARTED'


def test_unverifiable_pending_booking_makes_its_count_unknown(env):
    env.booking('p2', status='CANCELLATION_REQUESTED', jobs=[('g', 'ASSIGNED', '2027-01-24')],
                job_ids=['g', 'ghost'])
    _, counts = env.get('/admin/requests', {'view': 'visit_counts', 'from': '2027-01-18', 'to': '2027-01-31'})
    assert counts['counts']['cancellation_pending_visits'] == {'count': None, 'exact': False,
                                                               'reason': 'UNVERIFIABLE_VISIT_LINKS'}
    assert counts['counts']['cancellation_requests'] == {'count': 1, 'exact': True}


def test_legacy_untagged_visits_belong_to_the_primary_tenant_only(env):
    env.booking('u1', company=None, jobs=[('u', 'ASSIGNED', '2027-01-21')])
    rows, _ = all_pages(env, {'view': 'visits', 'queue': 'assigned'})
    assert [r['job_id'] for r in rows] == ['u']
    code, body = env.get('/admin/requests', {'view': 'visits', 'queue': 'assigned'}, company=OTHER,
                         email='o@example.test')
    assert code == 200 and body['visits'] == []


def test_roles(env):
    _mixed(env)
    assert env.get('/admin/requests', {'view': 'visit_counts'}, role='staff', email=SAM)[0] == 403
    assert env.get('/admin/requests', {'view': 'visits'}, role='client', email='c1@example.test')[0] == 403
    assert env.get('/admin/visits', {}, role='staff', email=SAM)[0] == 200       # canonical path → staff view
    assert env.get('/staff/visits', {}, role='owner')[0] == 403


# --- staff schedule ---------------------------------------------------------------------------------------

def test_staff_today_upcoming_history_only_their_own_visits(env):
    env.booking('s1', jobs=[('t1', 'ASSIGNED', '2027-01-20'),
                            ('t2', 'COMPLETED', '2027-01-20', {'completed_at': '2027-01-20T16:30:00Z'}),
                            ('t3', 'ASSIGNED', '2027-01-20', {'worker_id': ALEX, 'worker_name': 'Alex'}),
                            ('u1', 'ASSIGNED', '2027-01-23'), ('h1', 'COMPLETED', '2027-01-10',
                                                              {'completed_at': '2027-01-10T16:00:00Z'}),
                            ('h2', 'CANCELLED', '2027-01-12')])
    env.booking('x', company=OTHER, jobs=[('o1', 'ASSIGNED', '2027-01-20')])
    _, today = env.get('/admin/requests', {'view': 'visits', 'scope': 'today'}, role='staff', email=SAM)
    assert [r['job_id'] for r in today['visits']] == ['t1', 't2']
    _, up = env.get('/admin/requests', {'view': 'visits', 'scope': 'upcoming'}, role='staff', email=SAM)
    assert [r['job_id'] for r in up['visits']] == ['u1']
    _, hist = env.get('/admin/requests', {'view': 'visits', 'scope': 'history'}, role='staff', email=SAM)
    assert [r['job_id'] for r in hist['visits']] == ['h1', 'h2', 't2']
    assert all('client_id' not in r and set(r['staff']) == {'worker_name'} for r in today['visits'])
    _, alex = env.get('/admin/requests', {'view': 'visits', 'scope': 'today'}, role='staff', email=ALEX)
    assert [r['job_id'] for r in alex['visits']] == ['t3']


# --- booking detail summary and history -------------------------------------------------------------------

def _detail(env, rid, client='c1', role='owner', email=OWNER):
    return env.get(f'/admin/requests/{rid}', {'clientId': client}, role=role, email=email,
                   path_params={'requestId': rid})


def test_mixed_outcome_summary_and_available_history(env):
    audit = [{'status': 'CANCELLATION_REQUESTED', 'timestamp': '2027-01-10T10:00:00Z', 'by': 'CLIENT#c1'},
             {'status': 'ASSIGNED', 'decision': 'DENY', 'timestamp': '2027-01-10T12:00:00Z',
              'cancellation_request_id': 'cyc-1', 'actor': OWNER, 'note': 'internal'},
             {'status': 'CANCELLATION_REQUESTED', 'timestamp': '2027-01-15T10:00:00Z', 'by': 'CLIENT#c1'},
             {'status': 'CANCELLED', 'decision': 'APPROVE', 'timestamp': '2027-01-15T12:00:00Z'}]
    env.booking('h1', status='CANCELLED', audit_log=audit, cancellation_request_id='cyc-2',
                cancellation_decision='APPROVE',
                jobs=[('a', 'COMPLETED', '2027-01-12', {'completed_at': '2027-01-12T17:00:00Z'}),
                      ('b', 'CANCELLED', '2027-01-16')])
    code, body = _detail(env, 'h1')
    assert code == 200
    s = body['visit_summary']
    assert (s['outcome'], s['completed'], s['cancelled'], s['total']) == ('PARTIALLY_COMPLETED_CANCELLED', 1, 1, 2)
    h = body['cancellation_history']
    assert [e['type'] for e in h['entries']] == ['REQUEST', 'DECISION', 'REQUEST', 'DECISION']
    assert [e.get('correlation') for e in h['entries']] == ['UNLINKED', 'LINKED', 'UNLINKED', 'UNLINKED']
    assert h['complete'] is False
    assert set(h['gaps']) == {'REQUEST_ENTRIES_HAVE_NO_CYCLE_ID', 'LEGACY_DECISION_WITHOUT_CYCLE_ID'}
    assert 'actor' not in json.dumps(h['entries']) and 'internal' not in json.dumps(h['entries'])


@pytest.mark.parametrize('over, outcome', [
    ({'job_ids': vr_drop, 'job_id': 'x'}, 'ACTIVE'),            # singular legacy job_id
    ({'job_ids': ['x'], 'job_id': 'x'}, 'ACTIVE'),
    ({'job_ids': ['x', 'ghost']}, 'UNVERIFIABLE'),              # missing linked visit
    ({'job_ids': ['x', 'bad id']}, 'UNVERIFIABLE'),             # malformed link
    ({'job_ids': vr_drop}, 'NO_VISITS'),                        # legacy parent-only
])
def test_legacy_and_malformed_links_in_the_summary(env, over, outcome):
    env.booking('l1', **over)
    if outcome != 'NO_VISITS':
        env.visit('x', 'l1', 'ASSIGNED', '2027-01-21')
    code, body = _detail(env, 'l1')
    assert code == 200 and body['visit_summary']['outcome'] == outcome


def test_untagged_visit_link_is_unverifiable_and_foreign_link_is_excluded(env):
    env.booking('l2', job_ids=['n', 'f'])
    env.visit('n', 'l2', 'ASSIGNED', '2027-01-21', company_id=None)
    env.visit('f', 'l2', 'ASSIGNED', '2027-01-21', company=OTHER)
    # The existing detail route refuses a booking with a foreign child (403, unchanged); the
    # summary builder itself classifies the links honestly.
    assert _detail(env, 'l2')[0] == 403
    booking = env.table.get_item(Key={'PK': 'REQ#l2', 'SK': 'CLIENT#c1'})['Item']
    body = vr.booking_detail_extras(env.table, booking, TENANT)
    s = body['visit_summary']
    assert s['unverifiable'] == 1 and s['excluded_other_tenant'] == 1 and s['outcome'] == 'UNVERIFIABLE'
    assert [v['job_id'] for v in body['visits']] == []


def test_follow_ups_show_unresolved_recovery(env):
    env.booking('f1', status='CANCELLED', direct_cancellation_id='d-1',
                sync_failures=[{'type': 'GOOGLE_CALENDAR', 'code': 'CALENDAR_CLEANUP_FAILED',
                                'error': 'raw provider text', 'timestamp': '2027-01-15T12:00:00Z'}],
                jobs=[('a', 'CANCELLED', '2027-01-21', {'google_event_id': 'evt-a'})])
    _, body = _detail(env, 'f1')
    f = body['follow_ups']
    assert f['recovery_available'] is True and f['calendar_cleanup_pending'] is True
    assert f['recorded_failures'][0]['code'] == 'CALENDAR_CLEANUP_FAILED'
    assert 'raw provider text' not in json.dumps(f)


def test_staff_detail_has_no_owner_extras(env):
    env.booking('d1', jobs=[('a', 'ASSIGNED', '2027-01-21')], worker_id=SAM)
    code, body = _detail(env, 'd1', role='staff', email=SAM)
    assert code == 200 and 'cancellation_history' not in body and 'follow_ups' not in body


# --- client visits ----------------------------------------------------------------------------------------

def _client(env, rid, client='c1', email='c1@example.test', company=TENANT):
    with patch('common.auth.resolve_client_identity', return_value=client):
        return env.get('/client/requests', {'view': 'visits', 'request_id': rid}, role='client',
                       email=email, company=company)


ALLOWED_TOP = {'request_id', 'service_type', 'pet_names', 'booking_status', 'summary', 'visits'}
ALLOWED_VISIT = {'visit_number', 'visit_date', 'window', 'service_type', 'outcome', 'completed_at',
                 'staff_first_name'}


def test_client_sees_a_strict_allowlist_of_their_own_visits(env):
    env.booking('c', status='CANCELLED', audit_log=[{'actor': OWNER, 'note': 'internal'}],
                jobs=[('a', 'COMPLETED', '2027-01-12', {'completed_at': '2027-01-12T17:00:00Z',
                                                        'completed_by': SAM, 'visit_notes': 'key under mat',
                                                        'started_at': '2027-01-12T16:00:00Z'}),
                      ('b', 'CANCELLED', '2027-01-16')])
    code, body = _client(env, 'c')
    assert code == 200
    assert set(body) == ALLOWED_TOP and all(set(v) == ALLOWED_VISIT for v in body['visits'])
    text = json.dumps(body)
    for secret in ('key under mat', SAM, 'Sam Sitter', OWNER, 'internal', TENANT, 'JOB#', 'job_id'):
        assert secret not in text
    a, b = body['visits']
    assert a['outcome'] == 'COMPLETED' and a['staff_first_name'] == 'Sam' and a['completed_at']
    assert b['outcome'] == 'CANCELLED' and b['completed_at'] is None and b['staff_first_name'] is None
    assert body['summary']['outcome'] == 'PARTIALLY_COMPLETED_CANCELLED'


@pytest.mark.parametrize('case', ['other_client', 'other_tenant', 'missing', 'bad_id'])
def test_client_cannot_read_other_bookings(env, case):
    env.booking('mine', jobs=[('a', 'ASSIGNED', '2027-01-21')])
    env.booking('theirs', client='c2', jobs=[('b', 'ASSIGNED', '2027-01-21')], client_email='c2@example.test')
    if case == 'other_client':
        code, _ = _client(env, 'theirs')
    elif case == 'other_tenant':
        code, _ = _client(env, 'mine', company=OTHER)
    elif case == 'missing':
        code, _ = _client(env, 'nope')
    else:
        code, _ = _client(env, 'x#REQ#theirs')
    assert code == 404


def test_staff_first_name_never_exposes_an_email(env):
    env.booking('e', jobs=[('a', 'ASSIGNED', '2027-01-21', {'worker_name': SAM})])
    _, body = _client(env, 'e')
    assert body['visits'][0]['staff_first_name'] is None


def test_existing_client_booking_list_is_unchanged(env):
    env.booking('c', jobs=[('a', 'ASSIGNED', '2027-01-21')])
    with patch('common.auth.resolve_client_identity', return_value='c1'):
        code, body = env.get('/client/requests', {}, role='client', email='c1@example.test')
    assert code == 200 and 'requests' in body and 'visits' not in body
