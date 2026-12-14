"""R1 correction: the new-customer lifecycle through the real review handler.

Traced lifecycle (source, 2026-12-14):
  1. Public intake  -> REQ#<id>/CLIENT#<submission uuid>, workflow CUSTOMER_INTAKE,
     source public_intake; no client profile, no portal access.
  2. Owner verifies the Meet & Greet on the request -> CLIENT#<uuid>/METADATA
     (tenant-tagged) and the request moves to MG_COMPLETED.
  3. Owner approves -> job creation is triggered and the client profile is
     auto-created/linked under a NEW id (portal_enabled stays False).
  4. The client cannot see a quote for the intake request (GET /client/quotes
     resolves under their own profile id), so onboarding approval cannot require
     an accepted quote.
  5. Later visit bookings from the portal (under the profile id) need the full
     gate: tenant-tagged Meet & Greet on that profile + accepted quote + payment.
  6. Final correction: when step 3 CREATES the profile from this intake, the
     verified, tenant-tagged Meet & Greet is kept on the new profile (with
     provenance and an audit entry), so the first visit needs no second verify.
     Email-matched existing profiles never receive it.

Moto evaluates the real writes; job invocation and notifications are mocked.
"""
import json
import os
import sys
from contextlib import ExitStack
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import boto3
import pytest
from moto import mock_aws

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'backend'))

from common import approval_gate as ag  # noqa: E402
from handlers import review_handler as rv  # noqa: E402

TENANT = 'tog_and_dogs'
OTHER = 'test_tenant_alpha'
SUBMISSION_ID = 'a1b2c3d4-0000-4000-8000-intake000001'


def review_event(body, role='owner', company=TENANT):
    return {
        'httpMethod': 'POST', 'path': '/admin/review', 'body': json.dumps(body),
        'requestContext': {'authorizer': {'claims': {
            'sub': f'sub-{role}', 'email': f'{role}@example.test', 'email_verified': 'true',
            'cognito:groups': role, 'custom:company_id': company,
        }}},
    }


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv('TENANT_RESOLUTION_MODE', 'multi')
    monkeypatch.setenv('JOB_FUNCTION_NAME', 'offline-job-fn')
    with mock_aws():
        table = boto3.resource('dynamodb', region_name='us-east-1').create_table(
            TableName='r1-new-customer',
            KeySchema=[{'AttributeName': 'PK', 'KeyType': 'HASH'},
                       {'AttributeName': 'SK', 'KeyType': 'RANGE'}],
            AttributeDefinitions=[{'AttributeName': k, 'AttributeType': 'S'} for k in ('PK', 'SK')],
            BillingMode='PAY_PER_REQUEST',
        )
        lambda_client = MagicMock()

        def seed_intake(key='intake-1', status='PENDING_REVIEW', company=TENANT, **over):
            item = {
                'PK': f'REQ#{key}', 'SK': f'CLIENT#{SUBMISSION_ID}', 'request_id': key,
                'client_id': SUBMISSION_ID, 'company_id': company, 'status': status,
                'workflow_type': 'CUSTOMER_INTAKE', 'source': 'public_intake',
                'client_name': 'New Customer', 'client_email': 'new.customer@example.test',
                'pet_names': 'Biscuit', 'service_type': 'WALK_30MIN',
                'start_date': '2030-02-01', 'end_date': '2030-02-01', 'entity_type': 'REQUEST',
            }
            item.update(over)
            table.put_item(Item={k: v for k, v in item.items() if v is not None})

        def get(pk, sk):
            return table.get_item(Key={'PK': pk, 'SK': sk}, ConsistentRead=True).get('Item')

        def review(body, role='owner', company=TENANT):
            return rv.handler(review_event(body, role=role, company=company), None)

        def profiles():
            from boto3.dynamodb.conditions import Key
            return table.query(KeyConditionExpression=Key('PK').eq(f'COMPANY#{TENANT}')
                               & Key('SK').begins_with('CLIENT#')).get('Items', [])

        with ExitStack() as stack:
            stack.enter_context(patch('common.db.table', table))
            stack.enter_context(patch('common.client_profile.table', table))
            stack.enter_context(patch.object(rv, 'table', table))
            stack.enter_context(patch('common.cascade.table', table))
            stack.enter_context(patch('common.entitlement.require_active_tenant', return_value=None))
            stack.enter_context(patch('common.entitlement.get_active_client_count', return_value=0))
            stack.enter_context(patch('common.entitlement.check_limit', return_value=None))
            stack.enter_context(patch.object(rv.boto3, 'client', return_value=lambda_client))
            side = SimpleNamespace(
                audit=stack.enter_context(patch.object(rv, 'log_action')),
                notify=stack.enter_context(patch.object(rv, 'notify_event',
                                                        return_value={'success': True, 'message': 'sent'})),
                sync=stack.enter_context(patch.object(rv, 'sync_calendar_event',
                                                      return_value={'status': 'skipped'})),
                job=lambda_client,
            )
            yield SimpleNamespace(table=table, seed_intake=seed_intake, get=get, review=review,
                                  profiles=profiles, side=side)


def body_of(res):
    return json.loads(res['body'])


def test_new_customer_completes_onboarding(env):
    env.seed_intake()
    # Meet & Greet verified on the request (request-level verify).
    res = env.review({'request_id': 'intake-1', 'client_id': SUBMISSION_ID, 'status': 'VERIFY_MEET_GREET'})
    assert res['statusCode'] == 200, res['body']
    assert env.get('REQ#intake-1', f'CLIENT#{SUBMISSION_ID}')['status'] == 'MG_COMPLETED'
    meta = env.get(f'CLIENT#{SUBMISSION_ID}', 'METADATA')
    assert meta['meet_and_greet_completed'] is True and meta['company_id'] == TENANT

    # Owner approval succeeds without a quote (the client cannot see one yet).
    res = env.review({'request_id': 'intake-1', 'client_id': SUBMISSION_ID, 'status': 'APPROVED'})
    assert res['statusCode'] == 200, res['body']
    req = env.get('REQ#intake-1', f'CLIENT#{SUBMISSION_ID}')
    assert req['status'] == 'APPROVED'
    # Visit/job creation was triggered once, pinned to the request's tenant.
    assert env.side.job.invoke.call_count == 1
    payload = json.loads(env.side.job.invoke.call_args.kwargs['Payload'])
    assert payload['expected_company_id'] == TENANT and payload['request_id'] == 'intake-1'
    # Client profile auto-created under a NEW id, linked, no portal access granted.
    profs = env.profiles()
    assert len(profs) == 1
    assert profs[0]['portal_enabled'] is False and profs[0]['client_id'] != SUBMISSION_ID
    assert req['linked_client_profile_id'] == profs[0]['client_id']


@pytest.mark.parametrize('status', ['PENDING_REVIEW', 'PROFILE_CREATED', 'MG_COMPLETED', 'READY_FOR_APPROVAL'])
def test_unverified_new_customer_cannot_bypass_meet_greet(env, status):
    env.seed_intake(status=status)        # MG_COMPLETED status alone is not evidence
    before = env.get('REQ#intake-1', f'CLIENT#{SUBMISSION_ID}')
    res = env.review({'request_id': 'intake-1', 'client_id': SUBMISSION_ID, 'status': 'APPROVED'})
    assert res['statusCode'] in (400, 409), res['body']   # 400 only when the transition itself is invalid
    if res['statusCode'] == 409:
        assert body_of(res)['code'] == ag.CODE_MEET_GREET
    assert env.get('REQ#intake-1', f'CLIENT#{SUBMISSION_ID}') == before
    # No unsafe side effects: no job, no profile, no notification, no audit, no calendar.
    env.side.job.invoke.assert_not_called()
    assert env.profiles() == []
    env.side.notify.assert_not_called()
    env.side.audit.assert_not_called()
    env.side.sync.assert_not_called()


def test_untagged_or_foreign_meet_greet_record_is_not_evidence(env):
    env.seed_intake(status='MG_COMPLETED')
    env.table.put_item(Item={'PK': f'CLIENT#{SUBMISSION_ID}', 'SK': 'METADATA',
                             'meet_and_greet_completed': True})               # legacy, no tenant tag
    res = env.review({'request_id': 'intake-1', 'client_id': SUBMISSION_ID, 'status': 'APPROVED'})
    assert res['statusCode'] == 409 and body_of(res)['code'] == ag.CODE_MEET_GREET
    env.table.put_item(Item={'PK': f'CLIENT#{SUBMISSION_ID}', 'SK': 'METADATA',
                             'meet_and_greet_completed': True, 'company_id': OTHER})
    res = env.review({'request_id': 'intake-1', 'client_id': SUBMISSION_ID, 'status': 'APPROVED'})
    assert res['statusCode'] == 409 and body_of(res)['code'] == ag.CODE_MEET_GREET
    env.side.job.invoke.assert_not_called()


@pytest.mark.parametrize('role', ['staff', 'client'])
def test_no_privilege_escalation_on_new_customer_onboarding(env, role):
    env.seed_intake()
    for status in ('VERIFY_MEET_GREET', 'APPROVED'):
        res = env.review({'request_id': 'intake-1', 'client_id': SUBMISSION_ID, 'status': status}, role=role)
        assert res['statusCode'] == 403
    assert env.get(f'CLIENT#{SUBMISSION_ID}', 'METADATA') is None
    assert env.get('REQ#intake-1', f'CLIENT#{SUBMISSION_ID}')['status'] == 'PENDING_REVIEW'
    env.side.job.invoke.assert_not_called()


def test_cross_tenant_owner_cannot_onboard_another_tenants_customer(env):
    env.seed_intake(company=OTHER)
    res = env.review({'request_id': 'intake-1', 'client_id': SUBMISSION_ID, 'status': 'VERIFY_MEET_GREET'})
    assert res['statusCode'] == 403
    res = env.review({'request_id': 'intake-1', 'client_id': SUBMISSION_ID, 'status': 'APPROVED'})
    assert res['statusCode'] == 403
    env.side.job.invoke.assert_not_called()
    assert env.profiles() == []


def seed_visit(env, profile_id, key='visit-1'):
    env.table.put_item(Item={
        'PK': f'REQ#{key}', 'SK': f'CLIENT#{profile_id}', 'request_id': key, 'client_id': profile_id,
        'company_id': TENANT, 'status': 'QUOTE_SENT', 'workflow_type': 'VISIT_BOOKING',
        'client_name': 'New Customer', 'pet_names': 'Biscuit', 'service_type': 'WALK_30MIN',
        'start_date': '2030-03-01', 'end_date': '2030-03-01', 'quote_status': 'SENT',
        'quote_revision': Decimal('1'), 'quote_amount_cents': Decimal('4000'), 'payment_requirement': 'NONE',
    })


def onboard(env):
    env.seed_intake()
    assert env.review({'request_id': 'intake-1', 'client_id': SUBMISSION_ID,
                       'status': 'VERIFY_MEET_GREET'})['statusCode'] == 200
    assert env.review({'request_id': 'intake-1', 'client_id': SUBMISSION_ID,
                       'status': 'APPROVED'})['statusCode'] == 200
    return env.profiles()[0]['client_id']


def test_verified_new_customer_does_not_repeat_meet_greet_before_first_visit(env):
    """End to end: intake -> verified Meet & Greet -> onboarding approval -> first
    portal visit booking. The profile created from the intake keeps the verified
    evidence, so the first visit needs only the accepted quote (no second verify)."""
    env.seed_intake()
    env.review({'request_id': 'intake-1', 'client_id': SUBMISSION_ID, 'status': 'VERIFY_MEET_GREET'})
    source_before = env.get(f'CLIENT#{SUBMISSION_ID}', 'METADATA')
    assert env.review({'request_id': 'intake-1', 'client_id': SUBMISSION_ID, 'status': 'APPROVED'})['statusCode'] == 200
    profile_id = env.profiles()[0]['client_id']

    # Evidence on the new profile, with provenance; original evidence unchanged.
    meta = env.get(f'CLIENT#{profile_id}', 'METADATA')
    assert meta['meet_and_greet_completed'] is True and meta['company_id'] == TENANT
    assert meta['meet_and_greet_source'] == 'INTAKE_PROFILE_CREATED'
    assert meta['meet_and_greet_source_client_id'] == SUBMISSION_ID
    assert meta['meet_and_greet_source_request_id'] == 'intake-1'
    assert meta['meet_and_greet_carried_by'] == 'owner@example.test'
    assert env.get(f'CLIENT#{SUBMISSION_ID}', 'METADATA') == source_before
    audit = env.get('REQ#intake-1', f'CLIENT#{SUBMISSION_ID}')['audit_log']
    carried = [a for a in audit if a.get('action') == 'MEET_GREET_CARRIED_TO_PROFILE']
    assert len(carried) == 1 and carried[0]['client_profile_id'] == profile_id
    assert carried[0]['source_client_id'] == SUBMISSION_ID

    env.side.job.reset_mock()
    seed_visit(env, profile_id)
    # First visit: blocked only by the quote, never by Meet & Greet.
    res = env.review({'request_id': 'visit-1', 'client_id': profile_id, 'status': 'APPROVED'})
    assert res['statusCode'] == 409 and body_of(res)['code'] == ag.CODE_QUOTE
    env.table.update_item(Key={'PK': 'REQ#visit-1', 'SK': f'CLIENT#{profile_id}'},
                          UpdateExpression='SET quote_status = :a, quote_accepted_revision = :r',
                          ExpressionAttributeValues={':a': 'ACCEPTED', ':r': Decimal('1')})
    res = env.review({'request_id': 'visit-1', 'client_id': profile_id, 'status': 'APPROVED'})
    assert res['statusCode'] == 200, res['body']
    assert env.side.job.invoke.call_count == 1
    # No VERIFY_MEET_GREET happened after onboarding.
    assert env.get('REQ#visit-1', f'CLIENT#{profile_id}')['status'] == 'APPROVED'


def test_email_matched_existing_profile_never_receives_intake_meet_greet(env):
    """Identity is never inferred from email: linking to an existing profile does not
    confer the intake's Meet & Greet on it."""
    env.table.put_item(Item={'PK': f'COMPANY#{TENANT}', 'SK': 'CLIENT#client_exist1', 'company_id': TENANT,
                             'client_id': 'client_exist1', 'email': 'new.customer@example.test',
                             'is_active': True})
    env.seed_intake()
    env.review({'request_id': 'intake-1', 'client_id': SUBMISSION_ID, 'status': 'VERIFY_MEET_GREET'})
    assert env.review({'request_id': 'intake-1', 'client_id': SUBMISSION_ID, 'status': 'APPROVED'})['statusCode'] == 200
    assert env.get('REQ#intake-1', f'CLIENT#{SUBMISSION_ID}')['linked_client_profile_id'] == 'client_exist1'
    assert env.get('CLIENT#client_exist1', 'METADATA') is None
    seed_visit(env, 'client_exist1')
    res = env.review({'request_id': 'visit-1', 'client_id': 'client_exist1', 'status': 'APPROVED'})
    assert res['statusCode'] == 409 and body_of(res)['code'] == ag.CODE_MEET_GREET


def _call_carry(env, **over):
    from common import client_profile as cp
    args = dict(request_item=env.get('REQ#intake-1', f'CLIENT#{SUBMISSION_ID}'), request_id='intake-1',
                source_client_id=SUBMISSION_ID, profile_id='client_made1', company_id=TENANT,
                updated_by='owner@example.test')
    args.update(over)
    return cp.carry_verified_meet_greet_to_new_profile(**args)


def _seed_created_profile(env, **over):
    item = {'PK': f'COMPANY#{TENANT}', 'SK': 'CLIENT#client_made1', 'company_id': TENANT,
            'client_id': 'client_made1', 'auto_created': True, 'auto_created_from': 'intake-1',
            'source_request_id': 'intake-1', 'is_active': True}
    item.update(over)
    env.table.put_item(Item={k: v for k, v in item.items() if v is not None})


@pytest.mark.parametrize('source', [
    None,                                                          # never verified
    {'meet_and_greet_completed': True},                            # legacy, untagged
    {'meet_and_greet_completed': True, 'company_id': OTHER},       # other tenant
    {'meet_and_greet_completed': False, 'company_id': TENANT},     # not completed
    {'meet_and_greet_completed': 'true', 'company_id': TENANT},    # not a real True
])
def test_unverified_or_foreign_intake_cannot_confer_meet_greet(env, source):
    env.seed_intake(status='APPROVED')
    _seed_created_profile(env)
    if source is not None:
        env.table.put_item(Item={'PK': f'CLIENT#{SUBMISSION_ID}', 'SK': 'METADATA', **source})
    assert _call_carry(env)['carried'] is False
    assert env.get('CLIENT#client_made1', 'METADATA') is None


@pytest.mark.parametrize('profile_over, call_over', [
    ({'auto_created_from': 'other-intake'}, {}),        # profile made from another intake
    ({'source_request_id': 'other-intake'}, {}),
    ({'auto_created': None}, {}),                       # not an auto-created profile
    ({'company_id': OTHER}, {}),                        # profile tagged with another tenant
    ({'deleted_at': '2030-01-01'}, {}),                 # deleted profile
    ({}, {'company_id': OTHER}),                        # caller tenant differs from request
    ({}, {'profile_id': 'client_missing'}),             # no such profile
    ({}, {'profile_id': SUBMISSION_ID}),                # same id
    ({}, {'request_item': {'company_id': TENANT, 'workflow_type': 'VISIT_BOOKING'}}),
    ({}, {'request_item': {'company_id': OTHER, 'workflow_type': 'CUSTOMER_INTAKE'}}),   # foreign request
    ({}, {'request_item': {'workflow_type': 'CUSTOMER_INTAKE'}}),                        # untagged request
])
def test_carry_requires_tenant_verified_linkage(env, profile_over, call_over):
    env.seed_intake(status='APPROVED')
    _seed_created_profile(env, **profile_over)
    env.table.put_item(Item={'PK': f'CLIENT#{SUBMISSION_ID}', 'SK': 'METADATA',
                             'meet_and_greet_completed': True, 'company_id': TENANT})
    assert _call_carry(env, **call_over)['carried'] is False
    assert env.get('CLIENT#client_made1', 'METADATA') is None
    assert env.get('CLIENT#client_missing', 'METADATA') is None


def test_carry_never_overwrites_existing_profile_meet_greet_record(env):
    env.seed_intake(status='APPROVED')
    _seed_created_profile(env)
    env.table.put_item(Item={'PK': f'CLIENT#{SUBMISSION_ID}', 'SK': 'METADATA',
                             'meet_and_greet_completed': True, 'company_id': TENANT})
    existing = {'PK': 'CLIENT#client_made1', 'SK': 'METADATA', 'company_id': TENANT,
                'meet_and_greet_completed': False, 'note': 'owner set'}
    env.table.put_item(Item=existing)
    assert _call_carry(env) == {'carried': False, 'reason': 'profile meet & greet record already exists'}
    assert env.get('CLIENT#client_made1', 'METADATA') == existing


def test_carry_positive_unit(env):
    env.seed_intake(status='APPROVED')
    _seed_created_profile(env)
    env.table.put_item(Item={'PK': f'CLIENT#{SUBMISSION_ID}', 'SK': 'METADATA',
                             'meet_and_greet_completed': True, 'company_id': TENANT})
    assert _call_carry(env) == {'carried': True, 'reason': 'ok'}
    assert env.get('CLIENT#client_made1', 'METADATA')['meet_and_greet_completed'] is True


def test_new_clients_later_visit_booking_needs_the_full_gate(env):
    """After onboarding, the client's portal bookings live under the NEW profile id.
    The verified Meet & Greet is carried to that profile; the accepted current quote
    + payment rules still apply."""
    profile_id = onboard(env)
    env.side.job.reset_mock()
    seed_visit(env, profile_id)
    # Quote not accepted yet -> still blocked, no side effects.
    res = env.review({'request_id': 'visit-1', 'client_id': profile_id, 'status': 'APPROVED'})
    assert res['statusCode'] == 409 and body_of(res)['code'] == ag.CODE_QUOTE
    env.side.job.invoke.assert_not_called()
    # Client accepts the current revision -> approvable.
    env.table.update_item(Key={'PK': 'REQ#visit-1', 'SK': f'CLIENT#{profile_id}'},
                          UpdateExpression='SET quote_status = :a, quote_accepted_revision = :r',
                          ExpressionAttributeValues={':a': 'ACCEPTED', ':r': Decimal('1')})
    res = env.review({'request_id': 'visit-1', 'client_id': profile_id, 'status': 'APPROVED'})
    assert res['statusCode'] == 200, res['body']
    assert env.side.job.invoke.call_count == 1


def test_visit_booking_payment_requirement_still_enforced_for_new_clients(env):
    env.table.put_item(Item={'PK': f'COMPANY#{TENANT}', 'SK': 'CLIENT#client_new1',
                             'company_id': TENANT, 'client_id': 'client_new1'})
    env.table.put_item(Item={'PK': 'CLIENT#client_new1', 'SK': 'METADATA',
                             'company_id': TENANT, 'meet_and_greet_completed': True})
    env.table.put_item(Item={
        'PK': 'REQ#visit-2', 'SK': 'CLIENT#client_new1', 'request_id': 'visit-2', 'client_id': 'client_new1',
        'company_id': TENANT, 'status': 'QUOTE_SENT', 'workflow_type': 'VISIT_BOOKING',
        'client_name': 'New Customer', 'pet_names': 'Biscuit', 'start_date': '2030-03-02', 'end_date': '2030-03-02',
        'quote_status': 'ACCEPTED', 'quote_revision': Decimal('2'), 'quote_accepted_revision': Decimal('2'),
        'quote_amount_cents': Decimal('8000'), 'payment_requirement': 'DEPOSIT',
        'deposit_amount_cents': Decimal('2000'), 'payment_status': 'UNPAID',
    })
    res = env.review({'request_id': 'visit-2', 'client_id': 'client_new1', 'status': 'APPROVED'})
    assert res['statusCode'] == 409 and body_of(res)['code'] == ag.CODE_PAYMENT
    env.side.job.invoke.assert_not_called()
