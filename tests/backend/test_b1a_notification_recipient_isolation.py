"""
B1A: notification privacy, recipient isolation, ledger integrity and duplicate prevention.

Runs the real notification service and the real PostmarkClient payload builder against a moto
DynamoDB table that uses the deployed key schema (PK/SK + StatusIndex status/created_at).
The Postmark HTTP call is replaced by an in-memory fake; no network, no real provider.
"""
import io
import json
import os
import sys
import urllib.error
import uuid
from unittest.mock import patch

import boto3
import pytest
from moto import mock_aws

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'backend'))

from common.notifications import service  # noqa: E402
from common.notifications.config import NotificationConfig  # noqa: E402
from common.notifications.postmark_client import PostmarkClient  # noqa: E402

CLIENT = "client.b1a@example.com"
STAFF = "staff.b1a@example.com"
ADMIN = "admin.b1a@example.com"
OVERRIDE = "override.b1a@example.com"
TENANT = "tog_and_dogs"


def _create_table():
    ddb = boto3.resource("dynamodb", region_name="us-east-1")
    return ddb.create_table(
        TableName="b1a-notifications",
        KeySchema=[{"AttributeName": "PK", "KeyType": "HASH"}, {"AttributeName": "SK", "KeyType": "RANGE"}],
        AttributeDefinitions=[
            {"AttributeName": "PK", "AttributeType": "S"},
            {"AttributeName": "SK", "AttributeType": "S"},
            {"AttributeName": "status", "AttributeType": "S"},
            {"AttributeName": "created_at", "AttributeType": "S"},
        ],
        GlobalSecondaryIndexes=[{
            "IndexName": "StatusIndex",
            "KeySchema": [{"AttributeName": "status", "KeyType": "HASH"},
                          {"AttributeName": "created_at", "KeyType": "RANGE"}],
            "Projection": {"ProjectionType": "ALL"},
        }],
        BillingMode="PAY_PER_REQUEST",
    )


_INDEX_KEYS = {None: {"PK", "SK"}, "StatusIndex": {"status", "created_at", "PK", "SK"}}


class KeySchemaStrictTable:
    """moto accepts key attributes inside a Query FilterExpression; real DynamoDB rejects them
    ("Filter Expression can only contain non-primary key attributes"), which is the production
    ValidationException behind the fail-open dedup. This proxy applies that rule, then delegates."""

    def __init__(self, table):
        self._table = table
        self.fail_claim_sks = set()     # claim SKs whose put fails with a storage error
        self.fail_all_claims = False

    def __getattr__(self, name):
        return getattr(self._table, name)

    def put_item(self, **kwargs):
        item = kwargs.get("Item") or {}
        if str(item.get("PK", "")).startswith("NOTIFCLAIM#") and (
                self.fail_all_claims or item.get("SK") in self.fail_claim_sks):
            from botocore.exceptions import ClientError
            raise ClientError({"Error": {"Code": "ProvisionedThroughputExceededException",
                                         "Message": "internal arn:aws:dynamodb:us-east-1:123456789012:table/x"}},
                              "PutItem")
        return self._table.put_item(**kwargs)

    def query(self, **kwargs):
        from boto3.dynamodb.conditions import ConditionBase, ConditionExpressionBuilder
        flt = kwargs.get("FilterExpression")
        if isinstance(flt, ConditionBase):
            names = set(ConditionExpressionBuilder().build_expression(flt).attribute_name_placeholders.values())
            bad = sorted(names & _INDEX_KEYS.get(kwargs.get("IndexName"), {"PK", "SK"}))
            if bad:
                from botocore.exceptions import ClientError
                raise ClientError({"Error": {"Code": "ValidationException", "Message":
                                   "Filter Expression can only contain non-primary key attributes: "
                                   f"Primary key attribute: {bad[0]}"}}, "Query")
        return self._table.query(**kwargs)


def test_strict_table_rejects_key_attribute_filters_like_dynamodb():
    from boto3.dynamodb.conditions import Attr, Key
    from botocore.exceptions import ClientError

    class Dummy:
        def query(self, **kwargs):
            return {"Items": []}
    t = KeySchemaStrictTable(Dummy())
    assert t.query(IndexName="StatusIndex", KeyConditionExpression=Key("status").eq("sent"),
                   FilterExpression=Attr("request_id").eq("r")) == {"Items": []}
    with pytest.raises(ClientError) as ei:
        t.query(IndexName="StatusIndex", KeyConditionExpression=Key("status").eq("sent"),
                FilterExpression=Attr("request_id").eq("r") & Attr("created_at").gt("x"))
    assert ei.value.response["Error"]["Code"] == "ValidationException"


class FakePostmark:
    """Records every Postmark API payload; can fail chosen recipients; can run a hook mid-send."""

    def __init__(self):
        self.payloads = []
        self.fail_for = set()
        self.during_send = None

    def __call__(self, req, timeout=None):
        payload = json.loads(req.data.decode("utf-8"))
        self.payloads.append(payload)
        if self.during_send:
            hook, self.during_send = self.during_send, None
            hook(payload)
        if payload.get("To") in self.fail_for:
            raise urllib.error.HTTPError(req.full_url, 422, "Unprocessable", {},
                                         io.BytesIO(b'{"ErrorCode": 406, "Message": "Inactive recipient"}'))
        message_id = str(uuid.uuid4())

        class _Resp:
            def __enter__(self_inner):
                return self_inner

            def __exit__(self_inner, *a):
                return False

            def read(self_inner):
                return json.dumps({"MessageID": message_id, "To": payload.get("To")}).encode("utf-8")

        return _Resp()

    def sent_to(self):
        return [p.get("To") for p in self.payloads]


@pytest.fixture
def env():
    with mock_aws():
        table = KeySchemaStrictTable(_create_table())
        fake = FakePostmark()
        with patch("common.db.table", table), \
                patch("common.notifications.service.table", table), \
                patch.object(NotificationConfig, "ENABLED", True), \
                patch.object(NotificationConfig, "DRY_RUN", False), \
                patch.object(NotificationConfig, "NOTIFICATION_MODE", "external_provider"), \
                patch.object(NotificationConfig, "NOTIFICATION_PROVIDER", "postmark"), \
                patch.object(NotificationConfig, "ADMIN_EMAIL", ADMIN), \
                patch.object(NotificationConfig, "TEST_RECIPIENT_OVERRIDE", None), \
                patch.object(NotificationConfig, "POSTMARK_QUOTA_HARD_STOP", False), \
                patch.object(NotificationConfig, "NOTIFY_CLIENT_ON_CANCELLED", True), \
                patch.object(NotificationConfig, "NOTIFY_STAFF_ON_CANCELLED", True), \
                patch.object(NotificationConfig, "NOTIFY_ADMIN_ON_CANCELLED", True), \
                patch.object(NotificationConfig, "NOTIFY_STAFF_ON_ASSIGNMENT", True), \
                patch.object(NotificationConfig, "NOTIFY_CLIENT_ON_APPROVAL", True), \
                patch.object(PostmarkClient, "_get_server_token", return_value="test-token"), \
                patch("common.notifications.postmark_client.urllib.request.urlopen", fake):
            yield table, fake


def _record(cycle="cyc-1", company=TENANT, request_id="req-b1a-1"):
    return {
        "PK": f"REQ#{request_id}", "SK": "CLIENT#client-b1a",
        "request_id": request_id, "client_id": "client-b1a", "company_id": company,
        "client_email": CLIENT, "client_name": "B1A Client", "worker_id": STAFF,
        "pet_names": "ZZTEST", "service_type": "WALK_20MIN", "start_date": "2026-12-15",
        "end_date": "2026-12-16", "status": "CANCELLED", "cancellation_request_id": cycle,
        "updated_at": "2026-12-15T03:00:57.783389",
    }


def _ledger(table, **match):
    items = table.scan()["Items"]
    rows = [i for i in items if i.get("entity_type") == "NOTIFICATION_LEDGER"]
    return [r for r in rows if all(r.get(k) == v for k, v in match.items())]


# --- privacy / isolation -------------------------------------------------------------------------

def test_three_recipients_produce_three_independent_single_recipient_sends(env):
    table, fake = env
    res = service.notify_event("VISIT_CANCELLED", _record())
    assert res["success"] is True
    assert sorted(fake.sent_to()) == sorted([CLIENT, STAFF, ADMIN])
    for p in fake.payloads:
        assert "," not in p["To"] and ";" not in p["To"]
        assert not ({"Cc", "Bcc", "CC", "BCC"} & set(p))
        others = {CLIENT, STAFF, ADMIN} - {p["To"]}
        blob = json.dumps({k: v for k, v in p.items() if k != "To"})
        for o in others:
            assert o not in blob, f"{o} disclosed in message to {p['To']}"


def test_three_distinct_ledger_records_keyed_by_provider_message_id(env):
    table, fake = env
    service.notify_event("VISIT_CANCELLED", _record())
    rows = _ledger(table, event_type="VISIT_CANCELLED", status="sent")
    assert len(rows) == 3
    assert {r["recipient_email"] for r in rows} == {CLIENT, STAFF, ADMIN}
    assert len({r["PK"] for r in rows}) == 3
    assert len({r["provider_message_id"] for r in rows}) == 3
    for r in rows:
        assert r["PK"] == f"NOTIF#{r['provider_message_id']}"
        assert r["SK"] == "REQUEST#req-b1a-1"
        assert r["company_id"] == TENANT


def test_webhook_correlation_updates_only_the_matching_recipient(env):
    from handlers.postmark_webhook_handler import _update_ledger_status
    table, fake = env
    service.notify_event("VISIT_CANCELLED", _record())
    staff_row = _ledger(table, recipient_email=STAFF)[0]
    _update_ledger_status(staff_row["provider_message_id"], "bounced", "Hard bounce")
    after = {r["recipient_email"]: r["status"] for r in _ledger(table, event_type="VISIT_CANCELLED")}
    assert after == {CLIENT: "sent", STAFF: "bounced", ADMIN: "sent"}


def test_recipient_preference_still_respected(env):
    table, fake = env
    with patch.object(NotificationConfig, "NOTIFY_STAFF_ON_CANCELLED", False):
        service.notify_event("VISIT_CANCELLED", _record())
    assert sorted(fake.sent_to()) == sorted([CLIENT, ADMIN])
    assert _ledger(table, recipient_email=STAFF, status="skipped_disabled")


def test_test_recipient_override_keeps_one_recipient_per_message(env):
    table, fake = env
    with patch.object(NotificationConfig, "TEST_RECIPIENT_OVERRIDE", OVERRIDE):
        service.notify_event("VISIT_CANCELLED", _record())
    assert fake.sent_to() == [OVERRIDE, OVERRIDE, OVERRIDE]
    assert {r["recipient_email"] for r in _ledger(table, status="sent")} == {CLIENT, STAFF, ADMIN}


@pytest.mark.parametrize("adapter", ["postmark", "ses"])
def test_provider_adapters_refuse_multi_recipient_messages(env, adapter):
    table, fake = env
    if adapter == "postmark":
        result = PostmarkClient(NotificationConfig()).send_email([CLIENT, STAFF], "s", "t", "<p>h</p>")
        assert fake.payloads == []
    else:
        from common.notifications.ses_client import SESClient
        client = SESClient(NotificationConfig())
        with patch.object(NotificationConfig, "NOTIFICATION_MODE", "ses_production"), \
                patch.object(client, "ses") as ses:
            result = client.send_email([CLIENT, STAFF], "s", "t", "<p>h</p>")
            ses.send_email.assert_not_called()
    assert result["delivered"] is False


# --- single-recipient regression -----------------------------------------------------------------

def test_single_recipient_approval_unchanged(env):
    table, fake = env
    rec = _record()
    rec.update(status="APPROVED", approval_notification_status=None)
    res = service.notify_event("CUSTOMER_APPROVED", rec)
    assert res == {"success": True, "message": "Email sent."}
    assert fake.sent_to() == [CLIENT]
    rows = _ledger(table, event_type="CUSTOMER_APPROVED", status="sent")
    assert len(rows) == 1 and rows[0]["PK"] == f"NOTIF#{rows[0]['provider_message_id']}"
    req = table.get_item(Key={"PK": rec["PK"], "SK": rec["SK"]})["Item"]
    assert req["approval_notification_status"] == "Email sent."


# --- duplicate prevention on the deployed key schema ---------------------------------------------

def test_dedup_query_is_valid_on_deployed_key_schema(env):
    table, fake = env
    rec = _record()
    rec["status"] = "ASSIGNED"
    service.notify_event("STAFF_ASSIGNED", rec)
    assert fake.sent_to() == [STAFF]
    assert service._is_recent_duplicate("STAFF_ASSIGNED", STAFF, "req-b1a-1") is True
    assert service._is_recent_duplicate("STAFF_ASSIGNED", STAFF, "req-b1a-1", company_id=TENANT) is True
    # second multi-day fan-out call inside the window is suppressed
    service.notify_event("STAFF_ASSIGNED", rec)
    assert fake.sent_to() == [STAFF]
    assert _ledger(table, status="skipped_duplicate_window", recipient_email=STAFF)


def test_dedup_scoped_by_tenant_recipient_event_and_request(env):
    table, fake = env
    rec = _record()
    rec["status"] = "ASSIGNED"
    service.notify_event("STAFF_ASSIGNED", rec)
    assert service._is_recent_duplicate("STAFF_ASSIGNED", STAFF, "req-b1a-1", company_id="test_tenant_alpha") is False
    assert service._is_recent_duplicate("STAFF_ASSIGNED", CLIENT, "req-b1a-1", company_id=TENANT) is False
    assert service._is_recent_duplicate("VISIT_SCHEDULED", STAFF, "req-b1a-1", company_id=TENANT) is False
    assert service._is_recent_duplicate("STAFF_ASSIGNED", STAFF, "req-other", company_id=TENANT) is False


def test_retry_of_same_cancellation_cycle_sends_nothing_twice(env):
    table, fake = env
    service.notify_event("VISIT_CANCELLED", _record())
    res = service.notify_event("VISIT_CANCELLED", _record())
    assert len(fake.payloads) == 3
    assert res["success"] is True
    assert len(_ledger(table, status="sent")) == 3


def test_new_cancellation_cycle_is_not_suppressed(env):
    table, fake = env
    service.notify_event("VISIT_CANCELLED", _record(cycle="cyc-1"))
    service.notify_event("VISIT_CANCELLED", _record(cycle="cyc-2"))
    assert len(fake.payloads) == 6
    assert sorted(fake.sent_to()[3:]) == sorted([CLIENT, STAFF, ADMIN])


def test_partial_provider_failure_then_retry_only_resends_failed_recipient(env):
    table, fake = env
    fake.fail_for = {STAFF}
    first = service.notify_event("VISIT_CANCELLED", _record())
    assert first["success"] is False
    assert sorted(fake.sent_to()) == sorted([CLIENT, STAFF, ADMIN])
    assert {r["recipient_email"] for r in _ledger(table, status="sent")} == {CLIENT, ADMIN}
    assert {r["recipient_email"] for r in _ledger(table, status="failed")} == {STAFF}

    fake.fail_for = set()
    second = service.notify_event("VISIT_CANCELLED", _record())
    assert second["success"] is True
    assert fake.sent_to()[3:] == [STAFF]
    assert {r["recipient_email"] for r in _ledger(table, status="sent")} == {CLIENT, STAFF, ADMIN}


def test_concurrent_duplicate_attempt_does_not_double_send(env):
    """A second invocation for the same cycle that starts while the first is mid-send
    (claim held, provider call in flight) must not send to the in-flight recipient."""
    table, fake = env
    nested = {}

    def concurrent_attempt(_payload):
        nested["result"] = service.notify_event("VISIT_CANCELLED", _record())

    fake.during_send = concurrent_attempt
    service.notify_event("VISIT_CANCELLED", _record())
    tos = fake.sent_to()
    assert sorted(tos) == sorted([CLIENT, STAFF, ADMIN]), tos
    assert len(_ledger(table, status="sent")) == 3


def test_cross_tenant_same_cycle_is_independent(env):
    table, fake = env
    service.notify_event("VISIT_CANCELLED", _record(company=TENANT))
    service.notify_event("VISIT_CANCELLED", _record(company="test_tenant_alpha"))
    assert len(fake.payloads) == 6
    alpha = _ledger(table, company_id="test_tenant_alpha", status="sent")
    assert len(alpha) == 3


def test_payment_rate_limit_query_is_valid_on_deployed_key_schema(env):
    table, fake = env
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    for i in range(3):
        table.put_item(Item={"PK": f"NOTIF#pay-{i}", "SK": "REQUEST#req-pay", "entity_type": "NOTIFICATION_LEDGER",
                             "status": "sent", "created_at": now, "request_id": "req-pay",
                             "event_type": "PAYMENT_LINK_EMAIL", "recipient_email": CLIENT})
    assert service.check_payment_email_rate_limit("req-pay") is True
    assert service.check_payment_email_rate_limit("req-other") is False


# --- review corrections: single-mailbox destinations ----------------------------------------------

BYPASS_DESTINATIONS = [
    f"{CLIENT}, {STAFF}",
    f"{CLIENT},{STAFF}",
    f"{CLIENT};{STAFF}",
    f"B1A Client <{CLIENT}>, {STAFF}",
    f"group: {CLIENT}, {STAFF};",
    f"{CLIENT}\r\nBcc: {STAFF}",
    f"{CLIENT}\nCc: {STAFF}",
    f"B1A <{CLIENT}>\r\n",
    "not-an-email",
    "user@",
    "@example.com",
    "a@@example.com",
    "",
]

VALID_DESTINATIONS = [CLIENT, f"B1A Client <{CLIENT}>", f'"Client, B1A" <{CLIENT}>', f"  {CLIENT}  "]


@pytest.mark.parametrize("bad", BYPASS_DESTINATIONS)
def test_postmark_singleton_list_cannot_carry_multiple_or_malformed_destinations(env, bad):
    table, fake = env
    result = PostmarkClient(NotificationConfig()).send_email([bad], "s", "t", "<p>h</p>")
    assert result["delivered"] is False
    assert fake.payloads == []


@pytest.mark.parametrize("bad", BYPASS_DESTINATIONS)
def test_postmark_override_must_be_single_mailbox(env, bad):
    table, fake = env
    with patch.object(NotificationConfig, "TEST_RECIPIENT_OVERRIDE", bad or " "):
        result = PostmarkClient(NotificationConfig()).send_email([CLIENT], "s", "t", "<p>h</p>")
    assert result["delivered"] is False
    assert fake.payloads == []


@pytest.mark.parametrize("bad", BYPASS_DESTINATIONS)
def test_ses_singleton_list_and_override_cannot_bypass_isolation(env, bad):
    from common.notifications.ses_client import SESClient
    client = SESClient(NotificationConfig())
    with patch.object(NotificationConfig, "NOTIFICATION_MODE", "ses_production"), \
            patch.object(client, "ses") as ses:
        assert client.send_email([bad], "s", "t", "<p>h</p>")["delivered"] is False
        with patch.object(NotificationConfig, "TEST_RECIPIENT_OVERRIDE", bad or " "):
            assert client.send_email([CLIENT], "s", "t", "<p>h</p>")["delivered"] is False
        ses.send_email.assert_not_called()


@pytest.mark.parametrize("good", VALID_DESTINATIONS)
def test_supported_single_mailbox_formats_still_send(env, good):
    table, fake = env
    result = PostmarkClient(NotificationConfig()).send_email([good], "s", "t", "<p>h</p>")
    assert result["delivered"] is True
    assert fake.payloads[0]["To"] == good.strip()


def test_embedded_list_in_record_is_refused_and_other_recipients_still_delivered(env):
    table, fake = env
    rec = _record()
    rec["client_email"] = f"{CLIENT}, intruder.b1a@example.com"
    res = service.notify_event("VISIT_CANCELLED", rec)
    assert res["success"] is False
    assert sorted(fake.sent_to()) == sorted([STAFF, ADMIN])
    assert all("intruder" not in json.dumps(p) for p in fake.payloads)


# --- review corrections: claim storage failure withholds the send ---------------------------------

def test_claim_storage_failure_withholds_send_with_sanitized_result(env):
    table, fake = env
    table.fail_all_claims = True
    res = service.notify_event("VISIT_CANCELLED", _record())
    assert fake.payloads == []
    assert res["success"] is False
    assert "arn:" not in res["message"] and "Exception" not in res["message"]
    assert {r["recipient_email"] for r in _ledger(table, status="failed")} == {CLIENT, STAFF, ADMIN}
    # recoverable: once storage recovers, a retry of the same cycle delivers to everyone once
    table.fail_all_claims = False
    assert service.notify_event("VISIT_CANCELLED", _record())["success"] is True
    assert sorted(fake.sent_to()) == sorted([CLIENT, STAFF, ADMIN])


def test_claim_failure_for_one_recipient_preserves_other_deliveries(env):
    table, fake = env
    staff_sk = service._claim_keys(TENANT, "req-b1a-1", "VISIT_CANCELLED", "cancellation:cyc-1", STAFF)[1]
    table.fail_claim_sks = {staff_sk}
    res = service.notify_event("VISIT_CANCELLED", _record())
    assert res == {"success": False, "message": "Email sent to 2 of 3 recipients."}
    assert sorted(fake.sent_to()) == sorted([CLIENT, ADMIN])
    table.fail_claim_sks = set()
    service.notify_event("VISIT_CANCELLED", _record())
    assert fake.sent_to()[2:] == [STAFF]


# --- review corrections: claim ownership ------------------------------------------------------------

def _make_stale(table, claim_sk):
    pk = service._claim_keys(TENANT, "req-b1a-1", "VISIT_CANCELLED", "cancellation:cyc-1", STAFF)[0]
    table.update_item(Key={"PK": pk, "SK": claim_sk}, UpdateExpression="SET claimed_epoch = :e",
                      ExpressionAttributeValues={":e": 1})
    return pk


def _claim_row(table):
    pk, sk = service._claim_keys(TENANT, "req-b1a-1", "VISIT_CANCELLED", "cancellation:cyc-1", STAFF)
    return table.get_item(Key={"PK": pk, "SK": sk})["Item"]


@pytest.mark.parametrize("expired_delivered", [False, True])
def test_expired_execution_cannot_overwrite_or_release_newer_claim(env, expired_delivered):
    table, fake = env
    args = (TENANT, "req-b1a-1", "VISIT_CANCELLED", "cancellation:cyc-1", STAFF)
    state_a, claim_a = service._acquire_send_claim(*args)
    assert state_a == "acquired"
    _make_stale(table, _claim_row(table)["SK"])
    state_b, claim_b = service._acquire_send_claim(*args)
    assert state_b == "acquired"
    newer_owner = _claim_row(table).get("claim_owner")

    service._finish_send_claim(claim_a, expired_delivered, "msg-from-expired")
    row = _claim_row(table)
    assert row["claim_status"] == "pending"
    assert row.get("claim_owner") == newer_owner
    assert "provider_message_id" not in row

    service._finish_send_claim(claim_b, True, "msg-from-newer")
    row = _claim_row(table)
    assert row["claim_status"] == "sent" and row["provider_message_id"] == "msg-from-newer"
    # and the expired execution still cannot change it afterwards
    service._finish_send_claim(claim_a, False)
    assert _claim_row(table)["claim_status"] == "sent"
