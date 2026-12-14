"""R1 pilot approval gate: unit rules plus /admin/review and bulk-action integration.

Moto evaluates the real DynamoDB writes, so "blocked before side effects" is
checked against the stored records, not just return values.
"""
import json
import os
import sys
from contextlib import ExitStack
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import boto3
import pytest
from moto import mock_aws

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'backend'))

from common import approval_gate as ag  # noqa: E402
from handlers import review_handler as rv  # noqa: E402
from handlers import admin_handler as ah  # noqa: E402

TENANT = 'tog_and_dogs'
OTHER = 'test_tenant_alpha'
CLIENT = 'client-1'


# ---------------------------------------------------------------------------
# Unit rules (pure, fake reads)
# ---------------------------------------------------------------------------

def accepted_request(**over):
    item = {
        'PK': 'REQ#r1', 'SK': f'CLIENT#{CLIENT}', 'request_id': 'r1', 'client_id': CLIENT,
        'company_id': TENANT, 'status': 'QUOTE_SENT', 'workflow_type': 'VISIT_BOOKING',
        'quote_status': 'ACCEPTED', 'quote_revision': Decimal('2'),
        'quote_accepted_revision': Decimal('2'), 'quote_amount_cents': Decimal('12500'),
        'payment_requirement': 'NONE',
    }
    item.update(over)
    return item


def fake_reads(profile=True, meta=None):
    store = {}
    if profile:
        store[(f'COMPANY#{TENANT}', f'CLIENT#{CLIENT}')] = (
            profile if isinstance(profile, dict) else {'company_id': TENANT})
    store[(f'CLIENT#{CLIENT}', 'METADATA')] = (
        meta if meta is not None else {'company_id': TENANT, 'meet_and_greet_completed': True})
    return patch.object(ag, 'get_item', side_effect=lambda pk, sk: store.get((pk, sk)))


def decide(item, workflow=None, **reads):
    with fake_reads(**reads):
        return ag.evaluate_approval(item, TENANT, workflow)


def test_fully_satisfied_booking_is_approvable():
    d = decide(accepted_request())
    assert d.ok and d.code is None


@pytest.mark.parametrize('meta', [
    {},                                                        # no record at all
    {'meet_and_greet_completed': True},                       # legacy: no tenant tag
    {'company_id': OTHER, 'meet_and_greet_completed': True},  # other tenant
    {'company_id': TENANT, 'meet_and_greet_completed': False},
    {'company_id': TENANT, 'meet_and_greet_completed': 'true'},  # not a real boolean
])
def test_meet_greet_needs_tenant_tagged_client_evidence(meta):
    d = decide(accepted_request(), meta=meta)
    assert not d.ok and d.code == ag.CODE_MEET_GREET


def test_pet_flags_and_status_are_never_meet_greet_evidence():
    item = accepted_request(status='MG_COMPLETED', meet_and_greet_completed=True)
    d = decide(item, meta={'company_id': TENANT})
    assert d.code == ag.CODE_MEET_GREET


@pytest.mark.parametrize('over', [
    {'quote_status': None},
    {'quote_status': 'DRAFT'},
    {'quote_status': 'SENT'},
    {'quote_status': 'DECLINED'},
    {'quote_status': 'SUPERSEDED'},
    {'quote_status': 'NOT_REQUIRED'},                           # no implicit exemption
    {'quote_accepted_revision': Decimal('1')},                  # stale acceptance
    {'quote_accepted_revision': None},
    {'quote_revision': None},
    {'quote_amount_cents': Decimal('0')},                       # zero amount
    {'quote_amount_cents': None},
])
def test_quote_must_be_accepted_current_revision_above_zero(over):
    d = decide(accepted_request(**over))
    assert not d.ok and d.code == ag.CODE_QUOTE


def test_legacy_pet_pricing_is_not_a_quote():
    item = accepted_request()
    for k in ('quote_status', 'quote_revision', 'quote_accepted_revision', 'quote_amount_cents'):
        item.pop(k)
    item['payment_status'] = 'Paid in Full'
    assert decide(item).code == ag.CODE_QUOTE


@pytest.mark.parametrize('over,ok', [
    ({'payment_requirement': 'DEPOSIT', 'deposit_amount_cents': Decimal('5000'),
      'payment_status': 'UNPAID'}, False),
    ({'payment_requirement': 'DEPOSIT', 'deposit_amount_cents': Decimal('5000'),
      'payment_status': 'PARTIALLY_PAID', 'amount_paid_cents': Decimal('4999')}, False),
    ({'payment_requirement': 'DEPOSIT', 'deposit_amount_cents': Decimal('5000'),
      'payment_status': 'PARTIALLY_PAID', 'amount_paid_cents': Decimal('5000')}, True),
    ({'payment_requirement': 'FULL', 'payment_status': 'PARTIALLY_PAID',
      'amount_paid_cents': Decimal('12500')}, False),
    ({'payment_requirement': 'FULL', 'payment_status': 'PAID',
      'amount_paid_cents': Decimal('12500')}, True),
    ({'payment_requirement': 'FULL', 'payment_status': 'PAID',
      'amount_paid_cents': Decimal('100'), 'payment_waived_by': 'owner@x'}, False),  # no waiver
    ({'payment_requirement': 'BOGUS'}, False),
])
def test_existing_payment_readiness_is_preserved(over, ok):
    d = decide(accepted_request(**over))
    assert d.ok is ok
    if not ok:
        assert d.code == ag.CODE_PAYMENT


def test_visit_booking_needs_live_tenant_client_profile():
    assert decide(accepted_request(), profile=False).code == ag.CODE_TENANT
    assert decide(accepted_request(), profile={'company_id': TENANT,
                                               'deleted_at': '2026-01-01'}).code == ag.CODE_TENANT


def test_new_customer_intake_needs_tenant_and_meet_greet_but_no_quote():
    # The client has no profile/portal before this approval, so no quote can be
    # accepted yet; onboarding approval needs tenant + verified Meet & Greet only.
    intake = accepted_request(workflow_type='CUSTOMER_INTAKE', quote_status=None,
                              quote_revision=None, quote_accepted_revision=None,
                              quote_amount_cents=None)
    intake = {k: v for k, v in intake.items() if v is not None}
    assert decide(intake, workflow='CUSTOMER_INTAKE', profile=False).ok
    assert decide(dict(intake, quote_status='SENT'), profile=False).ok
    # ...but Meet & Greet and tenant are still required.
    assert decide(intake, profile=False, meta={'company_id': TENANT}).code == ag.CODE_MEET_GREET
    assert decide(intake, profile=False, meta={'meet_and_greet_completed': True}).code == ag.CODE_MEET_GREET
    assert decide(dict(intake, company_id=OTHER), profile=False).code == ag.CODE_TENANT


def test_intake_exemption_uses_only_the_stored_workflow_type():
    # A record whose stored workflow is not CUSTOMER_INTAKE never gets the exemption,
    # even if a caller (or a legacy heuristic) resolves it as an intake.
    legacy = accepted_request(quote_status='SENT', quote_accepted_revision=None)
    legacy.pop('workflow_type')
    assert decide(legacy, workflow='CUSTOMER_INTAKE').code == ag.CODE_QUOTE
    visit = accepted_request(quote_status='SENT', quote_accepted_revision=None)
    assert decide(visit, workflow='CUSTOMER_INTAKE').code == ag.CODE_QUOTE
    assert decide(dict(visit, workflow_type='customer_intake_x')).code == ag.CODE_QUOTE


def test_cross_tenant_request_is_blocked():
    assert decide(accepted_request(company_id=OTHER)).code == ag.CODE_TENANT


def test_legacy_request_without_company_id_belongs_to_default_tenant():
    item = accepted_request()
    item.pop('company_id')
    assert decide(item).ok


@pytest.mark.parametrize('current,target,expected', [
    ('PENDING_REVIEW', 'APPROVED', True),
    ('QUOTE_SENT', 'APPROVED', True),
    ('QUOTED', 'BOOKED', True),
    ('MG_COMPLETED', 'APPROVED', True),
    ('CANCELLED', 'APPROVED', True),          # restore is a new approval
    ('ASSIGNED', 'APPROVED', False),          # revert
    ('IN_PROGRESS', 'APPROVED', False),
    ('APPROVED', 'APPROVED', False),
    ('PENDING_REVIEW', 'QUOTE_NEEDED', False),
])
def test_requires_approval_gate(current, target, expected):
    assert ag.requires_approval_gate(current, target) is expected


def test_prior_approval_evidence():
    assert ag.has_prior_approval_evidence({'job_ids': ['j1']})
    assert ag.has_prior_approval_evidence({'audit_log': [{'to': 'APPROVED'}]})
    assert not ag.has_prior_approval_evidence({'audit_log': [{'to': 'QUOTE_NEEDED'}]})
    assert not ag.has_prior_approval_evidence({})


# ---------------------------------------------------------------------------
# Integration harness (moto)
# ---------------------------------------------------------------------------

def claims_event(path, body, role='owner', company=TENANT, method='POST'):
    return {
        'httpMethod': method, 'path': path, 'body': json.dumps(body),
        'requestContext': {'authorizer': {'claims': {
            'sub': 'sub-1', 'email': f'{role}@example.test', 'email_verified': 'true',
            'cognito:groups': role, 'custom:company_id': company,
        }}},
    }


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv('TENANT_RESOLUTION_MODE', 'multi')
    monkeypatch.delenv('JOB_FUNCTION_NAME', raising=False)
    with mock_aws():
        table = boto3.resource('dynamodb', region_name='us-east-1').create_table(
            TableName='r1-gate',
            KeySchema=[{'AttributeName': 'PK', 'KeyType': 'HASH'},
                       {'AttributeName': 'SK', 'KeyType': 'RANGE'}],
            AttributeDefinitions=[{'AttributeName': k, 'AttributeType': 'S'} for k in ('PK', 'SK')],
            BillingMode='PAY_PER_REQUEST',
        )

        def seed(key, status='QUOTE_SENT', **over):
            item = accepted_request(PK=f'REQ#{key}', request_id=key, status=status,
                                    client_name='Test Client', pet_names='Rex',
                                    start_date='2030-01-01', end_date='2030-01-01')
            item.update(over)
            item = {k: v for k, v in item.items() if v is not None}
            table.put_item(Item=item)

        def profile(meta=True, tenant_profile=True):
            if tenant_profile:
                table.put_item(Item={'PK': f'COMPANY#{TENANT}', 'SK': f'CLIENT#{CLIENT}',
                                     'company_id': TENANT, 'client_id': CLIENT})
            if meta:
                table.put_item(Item={'PK': f'CLIENT#{CLIENT}', 'SK': 'METADATA',
                                     'company_id': TENANT, 'meet_and_greet_completed': True})

        def req(key):
            return table.get_item(Key={'PK': f'REQ#{key}', 'SK': f'CLIENT#{CLIENT}'},
                                  ConsistentRead=True).get('Item')

        def meta():
            return table.get_item(Key={'PK': f'CLIENT#{CLIENT}', 'SK': 'METADATA'},
                                  ConsistentRead=True).get('Item')

        def review(key, status, role='owner', **extra):
            body = {'request_id': key, 'client_id': CLIENT, 'status': status}
            body.update(extra)
            return rv.handler(claims_event('/admin/review', body, role=role), None)

        def bulk(action, keys, role='owner'):
            body = {'action': action,
                    'records': [{'PK': f'REQ#{k}', 'SK': f'CLIENT#{CLIENT}'} for k in keys]}
            return ah.handler(claims_event('/admin/requests', body, role=role), None)

        with ExitStack() as stack:
            stack.enter_context(patch('common.db.table', table))
            stack.enter_context(patch.object(rv, 'table', table))
            stack.enter_context(patch.object(ah, 'table', table))
            stack.enter_context(patch('common.cascade.table', table))
            stack.enter_context(patch('common.entitlement.require_active_tenant', return_value=None))
            side = SimpleNamespace(
                rv_audit=stack.enter_context(patch.object(rv, 'log_action')),
                rv_notify=stack.enter_context(patch.object(
                    rv, 'notify_event', return_value={'success': True, 'message': 'sent'})),
                rv_sync=stack.enter_context(patch.object(rv, 'sync_calendar_event',
                                                         return_value={'status': 'skipped'})),
                ah_audit=stack.enter_context(patch.object(ah, 'log_action')),
                ah_notify=stack.enter_context(patch.object(ah, 'notify_event')),
                ah_sync=stack.enter_context(patch.object(ah, 'sync_calendar_event',
                                                         return_value={'status': 'skipped'})),
                ah_delete=stack.enter_context(patch.object(ah, 'delete_event', return_value=True)),
            )
            yield SimpleNamespace(table=table, seed=seed, profile=profile, req=req, meta=meta,
                                  review=review, bulk=bulk, side=side)


def assert_no_review_side_effects(env):
    env.side.rv_audit.assert_not_called()
    env.side.rv_notify.assert_not_called()
    env.side.rv_sync.assert_not_called()


# ---------------------------------------------------------------------------
# /admin/review
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('role', ['owner', 'admin'])
def test_review_approves_when_all_evidence_present(env, role):
    env.profile()
    env.seed('a1')
    res = env.review('a1', 'APPROVED', role=role)
    assert res['statusCode'] == 200, res['body']
    assert env.req('a1')['status'] == 'APPROVED'


@pytest.mark.parametrize('setup,code', [
    (dict(meta=False), ag.CODE_MEET_GREET),
    (dict(tenant_profile=False), ag.CODE_TENANT),
])
def test_review_blocks_missing_evidence_before_side_effects(env, setup, code):
    env.profile(**setup)
    env.seed('b1')
    before = env.req('b1')
    res = env.review('b1', 'APPROVED')
    assert res['statusCode'] == 409, res['body']
    assert json.loads(res['body'])['code'] == code
    assert env.req('b1') == before
    assert_no_review_side_effects(env)


@pytest.mark.parametrize('status', ['QUOTE_NEEDED', 'QUOTE_SENT', 'QUOTED', 'MG_COMPLETED',
                                    'PENDING_REVIEW'])
def test_no_status_based_bypass(env, status):
    env.profile(meta=False)
    env.table.put_item(Item={'PK': 'PET#pet-1', 'SK': f'CLIENT#{CLIENT}',
                             'meet_and_greet_completed': True})
    env.seed('s1', status=status, pet_id='pet-1')
    res = env.review('s1', 'APPROVED')
    assert res['statusCode'] in (400, 409), res['body']   # 400 only if transition itself invalid
    assert env.req('s1')['status'] == status
    assert_no_review_side_effects(env)


def test_review_blocks_unaccepted_quote(env):
    env.profile()
    env.seed('q1', quote_status='SENT', quote_accepted_revision=None)
    res = env.review('q1', 'APPROVED')
    assert res['statusCode'] == 409
    assert json.loads(res['body'])['code'] == ag.CODE_QUOTE
    assert env.req('q1')['status'] == 'QUOTE_SENT'


def test_review_restore_from_cancelled_is_gated(env):
    env.profile(meta=False)
    env.seed('c1', status='CANCELLED')
    res = env.review('c1', 'APPROVED')
    assert res['statusCode'] == 409
    assert env.req('c1')['status'] == 'CANCELLED'


def test_review_revert_assigned_to_approved_is_not_gated(env):
    env.seed('v1', status='ASSIGNED', worker_id='w@example.test')   # no client evidence at all
    res = env.review('v1', 'APPROVED')
    assert res['statusCode'] == 200, res['body']
    assert env.req('v1')['status'] == 'APPROVED'


@pytest.mark.parametrize('status', ['APPROVED', 'QUOTE_NEEDED', 'COMPLETED', 'VERIFY_MEET_GREET'])
def test_staff_cannot_change_status_through_review(env, status):
    env.profile()
    env.seed('st1', status='PENDING_REVIEW')
    before = env.req('st1')
    res = env.review('st1', status, role='staff')
    assert res['statusCode'] == 403
    assert env.req('st1') == before


def test_client_level_verify_requires_existing_tenant_profile(env):
    res = rv.handler(claims_event('/admin/review', {'client_id': CLIENT,
                                                    'status': 'VERIFY_MEET_GREET'}), None)
    assert res['statusCode'] == 403
    assert env.meta() is None                       # no stray metadata record


def test_client_level_verify_marks_client_only(env):
    env.profile(meta=False)
    env.seed('m1', status='QUOTE_SENT')
    before = env.req('m1')
    res = rv.handler(claims_event('/admin/review', {'client_id': CLIENT,
                                                    'status': 'VERIFY_MEET_GREET'}), None)
    assert res['statusCode'] == 200, res['body']
    assert env.meta()['meet_and_greet_completed'] is True
    assert env.meta()['company_id'] == TENANT
    assert env.req('m1') == before                  # booking status untouched
    res = env.review('m1', 'APPROVED')               # now approvable
    assert res['statusCode'] == 200, res['body']


# ---------------------------------------------------------------------------
# Bulk-action endpoint
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('action', ['APPROVED', 'ASSIGNED', 'COMPLETED', 'CANCELLED',
                                    'PENDING_REVIEW', 'MG_COMPLETED'])
def test_staff_cannot_use_bulk_status_actions(env, action):
    env.profile()
    env.seed('k1', status='PENDING_REVIEW')
    before = env.req('k1')
    res = env.bulk(action, ['k1'], role='staff')
    assert res['statusCode'] == 403
    assert env.req('k1') == before


@pytest.mark.parametrize('action', ['APPROVED', 'ASSIGNED'])
def test_bulk_approval_is_gated_per_record(env, action):
    env.profile(meta=False)
    env.seed('g1', status='PENDING_REVIEW')
    before = env.req('g1')
    res = env.bulk(action, ['g1'])
    assert res['statusCode'] == 200, res['body']
    body = json.loads(res['body'])
    assert body['success'] == 0 and body['skipped'] == 1
    assert body['failures'][0]['code'] == ag.CODE_MEET_GREET
    assert env.req('g1') == before
    env.side.ah_sync.assert_not_called()
    env.side.ah_notify.assert_not_called()
    env.side.ah_audit.assert_not_called()


def test_bulk_approval_succeeds_with_evidence(env):
    env.profile()
    env.seed('g2', status='QUOTE_SENT')
    res = env.bulk('APPROVED', ['g2'])
    body = json.loads(res['body'])
    assert body['success'] == 1, body
    assert env.req('g2')['status'] == 'APPROVED'


def test_bulk_assigned_on_already_approved_booking_is_not_regated(env):
    env.seed('g3', status='APPROVED')               # no client evidence: not a new approval
    res = env.bulk('ASSIGNED', ['g3'])
    assert json.loads(res['body'])['success'] == 1
    assert env.req('g3')['status'] == 'ASSIGNED'


def test_unarchive_never_approved_returns_to_pending_review(env):
    env.profile()
    env.seed('u1', status='ARCHIVED')                # quote accepted but never approved
    res = env.bulk('UNARCHIVE', ['u1'])
    assert res['statusCode'] == 200, res['body']
    assert env.req('u1')['status'] == 'PENDING_REVIEW'
    env.side.ah_sync.assert_not_called()


def test_unarchive_previously_approved_but_failing_gate_returns_to_pending_review(env):
    env.profile(meta=False)
    env.seed('u2', status='ARCHIVED', job_ids=['j1'])
    env.bulk('UNARCHIVE', ['u2'])
    assert env.req('u2')['status'] == 'PENDING_REVIEW'


def test_unarchive_previously_approved_and_passing_restores_approved(env):
    env.profile()
    env.seed('u3', status='ARCHIVED', audit_log=[{'to': 'APPROVED'}])
    env.bulk('UNARCHIVE', ['u3'])
    assert env.req('u3')['status'] == 'APPROVED'
