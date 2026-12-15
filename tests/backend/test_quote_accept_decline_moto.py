"""CP1 regression: client quote Accept / Decline through the REAL DynamoDB update_item path (moto).

Production defect (2026-12-15): the handler passed ExpressionAttributeValues (:exprev, :sent)
that no expression referenced; real DynamoDB rejects that with a ValidationException, so every
Accept/Decline returned 500 and nothing persisted. The stub-table tests could not see it.

These tests run the handler against a moto table (real request validation, real conditional
writes) with the real role, claims, tenant-ownership and company resolution. Only the Cognito
profile lookup (resolve_client_identity) and the tenant entitlement check are stubbed.
"""
import json
import os
import re
import sys
from decimal import Decimal

from botocore.exceptions import ClientError
from unittest.mock import patch

import boto3
import pytest
from moto import mock_aws

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'backend'))

from handlers import admin_handler as ah  # noqa: E402

TENANT = 'tog_and_dogs'
OTHER = 'test_tenant_alpha'
CLIENT = 'client-001'
RID = 'req-001'
KEY = {'PK': f'REQ#{RID}', 'SK': f'CLIENT#{CLIENT}'}


def event(action, body, company=TENANT):
    return {
        'httpMethod': 'POST', 'path': f'/client/quotes/{RID}/{action}',
        'pathParameters': {'requestId': RID}, 'queryStringParameters': {},
        'headers': {'origin': 'https://toganddogs.usmissionhero.com'},
        'body': json.dumps(body),
        'requestContext': {'authorizer': {'claims': {
            'sub': 'sub-client-1', 'email': 'client@example.test', 'email_verified': 'true',
            'cognito:groups': 'client', 'custom:company_id': company,
        }}},
    }


def sent_request(**over):
    item = {
        **KEY, 'entity_type': 'REQUEST', 'request_id': RID, 'client_id': CLIENT, 'company_id': TENANT,
        'workflow_type': 'VISIT_BOOKING', 'status': 'QUOTE_SENT', 'service_type': 'WALK_20MIN',
        'start_date': '2030-12-15', 'end_date': '2030-12-16',
        'quote_status': 'SENT', 'quote_revision': Decimal('1'), 'quote_amount_cents': Decimal('1000'),
        'currency': 'USD', 'payment_requirement': 'NONE', 'quote_sent_at': '2030-12-14T01:43:18Z',
        'quote_notes_internal': 'internal only',
        'audit_log': [{'action': 'QUOTE_SENT', 'at': '2030-12-14T01:43:18Z', 'quote_revision': Decimal('1')}],
    }
    item.update(over)
    return item


class StrictTable:
    """moto does not enforce DynamoDB's rule that every ExpressionAttributeValues key must be
    used by an expression. Real DynamoDB rejects the whole UpdateItem with a ValidationException
    (the production failure). This proxy applies that rule before delegating to the moto table.
    boto3 condition objects (Attr/Key) add their own placeholders at serialization time, so only
    caller-supplied values are checked against the caller-supplied expression strings."""

    def __init__(self, table):
        self._table = table

    def __getattr__(self, name):
        return getattr(self._table, name)

    def update_item(self, **kwargs):
        exprs = ' '.join(v for k, v in kwargs.items()
                         if k in ('UpdateExpression', 'ConditionExpression') and isinstance(v, str))
        unused = sorted(k for k in kwargs.get('ExpressionAttributeValues') or {}
                        if not re.search(re.escape(k) + r'(?![A-Za-z0-9_])', exprs))
        if unused:
            raise ClientError({'Error': {'Code': 'ValidationException', 'Message':
                               'Value provided in ExpressionAttributeValues unused in expressions: keys: {'
                               + ', '.join(unused) + '}'}}, 'UpdateItem')
        return self._table.update_item(**kwargs)


def test_strict_table_rejects_unused_values_like_dynamodb():
    class Dummy:
        def update_item(self, **kwargs):
            return {}
    t = StrictTable(Dummy())
    assert t.update_item(UpdateExpression='SET a = :a', ExpressionAttributeValues={':a': 1}) == {}
    with pytest.raises(ClientError) as ei:
        t.update_item(UpdateExpression='SET a = :a', ExpressionAttributeValues={':a': 1, ':ab': 2})
    assert ei.value.response['Error']['Code'] == 'ValidationException'


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv('TENANT_RESOLUTION_MODE', 'multi')
    with mock_aws():
        raw = boto3.resource('dynamodb', region_name='us-east-1').create_table(
            TableName='cp1-quote-accept',
            KeySchema=[{'AttributeName': 'PK', 'KeyType': 'HASH'}, {'AttributeName': 'SK', 'KeyType': 'RANGE'}],
            AttributeDefinitions=[{'AttributeName': k, 'AttributeType': 'S'} for k in ('PK', 'SK')],
            BillingMode='PAY_PER_REQUEST',
        )
        table = StrictTable(raw)
        with patch('common.db.table', table), patch.object(ah, 'table', table), \
                patch('common.auth.resolve_client_identity', return_value=CLIENT), \
                patch('common.entitlement.require_active_tenant', return_value=None):
            yield table


def get(table):
    return table.get_item(Key=KEY, ConsistentRead=True).get('Item')


def call(action, body, company=TENANT):
    res = ah.handler(event(action, body, company), None)
    return res['statusCode'], json.loads(res['body'])


def test_accept_persists_with_payment_requirement_none(env):
    env.put_item(Item=sent_request())
    code, body = call('accept', {'expected_revision': 1})
    assert code == 200, body
    assert body['quote_status'] == 'ACCEPTED' and body['quote_accepted_revision'] == 1
    assert body['booking_ready'] is True and body['payment_requirement'] == 'NONE'
    item = get(env)
    assert item['quote_status'] == 'ACCEPTED'
    assert item['quote_revision'] == 1 and item['quote_accepted_revision'] == 1
    assert item['quote_accepted_at'].endswith('Z') and item['updated_at'] == item['quote_accepted_at']
    assert item['status'] == 'QUOTE_SENT'                       # booking is never auto-approved
    assert 'payment_status' not in item                          # no payment field written
    last = item['audit_log'][-1]
    assert last['action'] == 'QUOTE_ACCEPTED' and last['quote_revision'] == 1
    assert last['at'] == item['quote_accepted_at'] and last['actor'] == 'client@example.test'
    assert len(item['audit_log']) == 2
    assert 'quote_notes_internal' not in json.dumps(body)        # no internal note in the response


def test_decline_persists_without_reason(env):
    env.put_item(Item=sent_request())
    code, body = call('decline', {'expected_revision': 1})
    assert code == 200, body
    item = get(env)
    assert item['quote_status'] == 'DECLINED' and item['quote_declined_revision'] == 1
    assert item['quote_declined_at'].endswith('Z') and 'quote_declined_reason_client' not in item
    assert item['status'] == 'QUOTE_SENT'
    assert item['audit_log'][-1]['action'] == 'QUOTE_DECLINED' and item['audit_log'][-1]['quote_revision'] == 1


def test_decline_persists_with_trimmed_reason(env):
    env.put_item(Item=sent_request())
    code, body = call('decline', {'expected_revision': 1, 'decline_reason': '  too costly  '})
    assert code == 200, body
    item = get(env)
    assert item['quote_status'] == 'DECLINED' and item['quote_declined_reason_client'] == 'too costly'
    assert body['quote_declined_reason_client'] == 'too costly'


@pytest.mark.parametrize('action', ['accept', 'decline'])
def test_stale_revision_rejected_without_write(env, action):
    env.put_item(Item=sent_request(quote_revision=Decimal('2')))
    before = get(env)
    code, _ = call(action, {'expected_revision': 1})
    assert code == 409
    assert get(env) == before


@pytest.mark.parametrize('action,status', [('accept', 'ACCEPTED'), ('accept', 'DRAFT'), ('decline', 'DECLINED'), ('decline', 'DRAFT')])
def test_non_sent_quote_rejected_without_write(env, action, status):
    env.put_item(Item=sent_request(quote_status=status))
    before = get(env)
    code, _ = call(action, {'expected_revision': 1})
    assert code == 409
    assert get(env) == before


@pytest.mark.parametrize('action,stored', [
    ('accept', {'quote_revision': Decimal('2')}),          # admin revised between read and write
    ('accept', {'quote_status': 'ACCEPTED'}),              # duplicate accept won the race
    ('decline', {'quote_revision': Decimal('2')}),
    ('decline', {'quote_status': 'ACCEPTED'}),
])
def test_concurrent_change_rejected_at_write_time(env, action, stored):
    # The handler reads a SENT rev-1 snapshot, but the stored item has moved on: only the
    # atomic ConditionExpression on the real write can catch this.
    env.put_item(Item=sent_request(**stored))
    before = get(env)
    snapshot = sent_request()
    with patch.object(ah, 'get_item', return_value=snapshot):
        code, body = call(action, {'expected_revision': 1})
    assert code == 409, body
    assert get(env) == before


@pytest.mark.parametrize('action', ['accept', 'decline'])
def test_other_clients_request_not_found_and_untouched(env, action):
    other = sent_request(**{'SK': 'CLIENT#client-999', 'client_id': 'client-999'})
    env.put_item(Item=other)
    code, _ = call(action, {'expected_revision': 1})
    assert code == 404
    assert env.get_item(Key={'PK': f'REQ#{RID}', 'SK': 'CLIENT#client-999'})['Item'] == other


@pytest.mark.parametrize('action', ['accept', 'decline'])
def test_cross_tenant_request_not_found_and_untouched(env, action):
    env.put_item(Item=sent_request(company_id=OTHER))
    before = get(env)
    code, _ = call(action, {'expected_revision': 1})           # caller's tenant is tog_and_dogs
    assert code == 404
    assert get(env) == before


def test_accept_is_not_repeatable(env):
    env.put_item(Item=sent_request())
    assert call('accept', {'expected_revision': 1})[0] == 200
    after = get(env)
    assert call('accept', {'expected_revision': 1})[0] == 409
    assert get(env) == after
