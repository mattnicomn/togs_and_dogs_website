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


def test_new_clients_later_visit_booking_needs_the_full_gate(env):
    """After onboarding, the client's portal bookings live under the NEW profile id.
    Its Meet & Greet must be recorded on that profile (client-level verify), and the
    accepted current quote + payment rules apply."""
    env.seed_intake()
    env.review({'request_id': 'intake-1', 'client_id': SUBMISSION_ID, 'status': 'VERIFY_MEET_GREET'})
    assert env.review({'request_id': 'intake-1', 'client_id': SUBMISSION_ID, 'status': 'APPROVED'})['statusCode'] == 200
    profile_id = env.profiles()[0]['client_id']
    env.side.job.reset_mock()

    visit = {
        'PK': 'REQ#visit-1', 'SK': f'CLIENT#{profile_id}', 'request_id': 'visit-1', 'client_id': profile_id,
        'company_id': TENANT, 'status': 'QUOTE_SENT', 'workflow_type': 'VISIT_BOOKING',
        'client_name': 'New Customer', 'pet_names': 'Biscuit', 'service_type': 'WALK_30MIN',
        'start_date': '2030-03-01', 'end_date': '2030-03-01', 'quote_status': 'SENT',
        'quote_revision': Decimal('1'), 'quote_amount_cents': Decimal('4000'), 'payment_requirement': 'NONE',
    }
    env.table.put_item(Item=visit)

    # Meet & Greet is recorded under the submission id, not the new profile id.
    res = env.review({'request_id': 'visit-1', 'client_id': profile_id, 'status': 'APPROVED'})
    assert res['statusCode'] == 409 and body_of(res)['code'] == ag.CODE_MEET_GREET
    # Owner confirms at the client level (R2 prompt) -> profile now has the evidence.
    res = env.review({'client_id': profile_id, 'status': 'VERIFY_MEET_GREET'})
    assert res['statusCode'] == 200, res['body']
    assert env.get('REQ#visit-1', f'CLIENT#{profile_id}')['status'] == 'QUOTE_SENT'   # unchanged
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
