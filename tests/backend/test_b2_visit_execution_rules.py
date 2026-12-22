"""B2: visit execution rules (start / complete) — unit rules + real admin handler on moto."""
import json
import os
import sys
from datetime import datetime, timezone
from unittest.mock import patch

import boto3
import pytest
from moto import mock_aws

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'backend'))

from common import visit_execution as vx  # noqa: E402
from handlers.admin_handler import handler as admin_handler  # noqa: E402

TENANT = "tog_and_dogs"
REQ = "req-b2"
CLIENT = "client-b2"
STAFF = "staff.b2@example.com"
UTC = timezone.utc


def at(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def job(job_id="j1", status="ASSIGNED", **kw):
    j = {"PK": f"JOB#{job_id}", "SK": f"REQ#{REQ}", "company_id": TENANT, "request_id": REQ,
         "client_id": CLIENT, "status": status, "worker_id": STAFF, "worker_name": "Sam",
         "service_type": "WALK_20MIN", "occurrence_date": "2026-12-15", "occurrence_window": "MIDDAY",
         "audit_log": [{"action": "WORKER_ASSIGNED"}]}
    j.update(kw)
    return j


# --- unit: schedule and eligibility -------------------------------------------------------------

@pytest.mark.parametrize("now, allowed, code, timing", [
    ("2026-12-14T23:00:00Z", False, vx.VISIT_NOT_YET_STARTABLE, None),   # future date
    ("2026-12-15T15:29:59Z", False, vx.VISIT_NOT_YET_STARTABLE, None),   # 10:29:59 EST
    ("2026-12-15T15:30:00Z", True, None, vx.START_ON_TIME),              # 10:30 window start
    ("2026-12-15T20:29:59Z", True, None, vx.START_ON_TIME),              # 15:29:59
    ("2026-12-15T20:30:00Z", True, None, vx.START_LATE),                 # 15:30 window end
    ("2026-12-16T04:59:59Z", True, None, vx.START_LATE),                 # 23:59:59 same business date
    ("2026-12-16T05:00:00Z", False, vx.VISIT_START_DATE_PASSED, None),   # next business date
    ("2026-12-16T14:00:00Z", False, vx.VISIT_START_DATE_PASSED, None),   # next day (no rollover)
])
def test_window_boundaries_and_late_start(now, allowed, code, timing):
    ok, c, msg, t, sched = vx.evaluate_start(job(), at(now))
    assert (ok, c, t) == (allowed, code, timing)
    if c == vx.VISIT_NOT_YET_STARTABLE:
        assert "can be started from Tue, Dec 15 at 10:30 AM" in msg
    if c == vx.VISIT_START_DATE_PASSED:
        assert "Contact the office" in msg


@pytest.mark.parametrize("day, window, expected_start", [
    ("2026-03-07", "MORNING", "2026-03-07T11:30:00Z"),   # EST before DST
    ("2026-03-08", "MORNING", "2026-03-08T10:30:00Z"),   # DST starts that night
    ("2026-10-31", "MORNING", "2026-10-31T10:30:00Z"),   # EDT
    ("2026-11-01", "MORNING", "2026-11-01T11:30:00Z"),   # DST ends that night
    ("2026-11-01", "EVENING", "2026-11-01T23:00:00Z"),
])
@pytest.mark.parametrize("zone", ["tzdb", "fallback"])
def test_business_timezone_and_dst_boundaries(day, window, expected_start, zone):
    z = vx._zone if zone == "tzdb" else None
    if zone == "tzdb" and vx._zone() is None:
        pytest.skip("platform tz database unavailable; fallback rule covered separately")
    sched = vx.visit_schedule(job(occurrence_date=day, occurrence_window=window), zone=z)
    assert sched["start"] == at(expected_start)


def test_fixed_overnight_crosses_midnight_in_business_time():
    j = job(service_type="OVERNIGHT", occurrence_window=None, occurrence_schedule_mode="fixed",
            canonical_schedule_mode="fixed", canonical_fixed_start_time="21:00",
            canonical_fixed_end_time="07:00", canonical_crosses_midnight=True, occurrence_date="2026-12-20")
    sched = vx.visit_schedule(j)
    assert (sched["kind"], sched["start"], sched["end"]) == ("fixed", at("2026-12-21T02:00:00Z"), at("2026-12-21T12:00:00Z"))
    assert vx.evaluate_start(j, at("2026-12-21T01:59:00Z"))[1] == vx.VISIT_NOT_YET_STARTABLE
    assert vx.evaluate_start(j, at("2026-12-21T03:00:00Z"))[3] == vx.START_ON_TIME
    # After midnight but inside the configured window (to 07:00 next day): still startable.
    assert vx.evaluate_start(j, at("2026-12-21T11:59:59Z"))[3] == vx.START_ON_TIME
    # Owner decision: the configured window end on the following day is the start deadline.
    assert vx.evaluate_start(j, at("2026-12-21T12:00:00Z"))[1] == vx.VISIT_START_DATE_PASSED
    assert vx.start_deadline(sched) == at("2026-12-21T12:00:00Z")


def test_overnight_deadline_follows_the_configured_end_time_not_a_hardcoded_07_00():
    j = job(service_type="OVERNIGHT", occurrence_window=None, occurrence_schedule_mode="fixed",
            canonical_schedule_mode="fixed", canonical_fixed_start_time="20:00",
            canonical_fixed_end_time="08:30", canonical_crosses_midnight=True, occurrence_date="2026-12-20")
    sched = vx.visit_schedule(j)
    assert vx.start_deadline(sched) == at("2026-12-21T13:30:00Z")      # 08:30 EST next day
    assert vx.evaluate_start(j, at("2026-12-21T13:00:00Z"))[3] == vx.START_ON_TIME
    assert vx.evaluate_start(j, at("2026-12-21T13:30:00Z"))[1] == vx.VISIT_START_DATE_PASSED
    # Without per-visit times the service configuration (shared/constants) supplies them.
    cfg = job(service_type="OVERNIGHT", occurrence_window=None, occurrence_schedule_mode="fixed",
              occurrence_date="2026-12-20")
    meta = vx._SERVICES["OVERNIGHT"]
    assert vx.visit_schedule(cfg)["end"] == vx.local_to_utc(
        vx.date(2026, 12, 21), vx._parse_hhmm(meta["fixedEndTime"]))


def test_late_start_deadline_respects_dst_end_of_day():
    # 2026-11-01: EDT -> EST overnight; business midnight ending Nov 1 is 05:00Z.
    j = job(occurrence_date="2026-11-01", occurrence_window="EVENING")
    sched = vx.visit_schedule(j)
    assert vx.start_deadline(sched) == at("2026-11-02T05:00:00Z")
    assert vx.evaluate_start(j, at("2026-11-02T04:59:00Z"))[3] == vx.START_LATE
    assert vx.evaluate_start(j, at("2026-11-02T05:00:00Z"))[1] == vx.VISIT_START_DATE_PASSED


@pytest.mark.parametrize("parent, code", [
    ("CANCELLATION_REQUESTED", vx.VISIT_CANCELLATION_PENDING),
    ("CANCELLED", vx.VISIT_CANCELLED),
])
def test_parent_cancellation_state_blocks_new_starts(parent, code):
    ok, c, msg, t, s = vx.evaluate_start(job(), at("2026-12-15T16:00:00Z"), parent_status=parent)
    assert (ok, c) == (False, code)
    # An already-started visit can still be completed while the cancellation is pending.
    assert vx.evaluate_complete(job(started_at="2026-12-15T16:00:00+00:00"))[0] is True
    assert vx.evaluate_start(job(), at("2026-12-15T16:00:00Z"), parent_status="ASSIGNED")[0] is True


@pytest.mark.parametrize("extra", [{"occurrence_window": None, "service_type": "WALK_30MIN"},
                                   {"occurrence_window": "ANYTIME"}, {"occurrence_window": "AFTERNOON"}])
def test_flexible_and_legacy_visits_use_the_whole_business_day(extra):
    j = job(**extra)
    sched = vx.visit_schedule(j)
    assert sched["kind"] == "date"
    assert sched["start"] == at("2026-12-15T05:00:00Z") and sched["end"] == at("2026-12-16T05:00:00Z")
    assert vx.evaluate_start(j, at("2026-12-15T04:59:00Z"))[0] is False
    assert vx.evaluate_start(j, at("2026-12-15T05:00:00Z"))[3] == vx.START_ON_TIME


def test_multiple_visits_same_date_are_independent():
    now = at("2026-12-15T16:00:00Z")   # 11:00 EST
    res = {w: vx.evaluate_start(job(job_id=w, service_type="CHECK_IN", occurrence_window=w), now)
           for w in ("MORNING", "MIDDAY", "EVENING")}
    assert res["MORNING"][3] == vx.START_LATE
    assert res["MIDDAY"][3] == vx.START_ON_TIME
    assert res["EVENING"][1] == vx.VISIT_NOT_YET_STARTABLE


@pytest.mark.parametrize("j, code", [
    (job(status="COMPLETED"), vx.VISIT_ALREADY_COMPLETED),
    (job(completed_at="2026-12-15T16:00:00+00:00"), vx.VISIT_ALREADY_COMPLETED),
    (job(status="CANCELLED"), vx.VISIT_CANCELLED),
    (job(status="JOB_CREATED"), vx.VISIT_NOT_ASSIGNED),
    (job(occurrence_date=None, start_date=None), vx.VISIT_SCHEDULE_UNKNOWN),
    (job(occurrence_date="12/15/2026"), vx.VISIT_SCHEDULE_UNKNOWN),
])
def test_start_refusals(j, code):
    assert vx.evaluate_start(j, at("2026-12-15T16:00:00Z"))[1] == code


@pytest.mark.parametrize("j, ok, code", [
    (job(), False, vx.VISIT_NOT_STARTED),
    (job(started_at="2026-12-15T16:00:00+00:00"), True, None),
    (job(status="CANCELLED", started_at="x"), False, vx.VISIT_CANCELLED),
    (job(status="JOB_CREATED"), False, vx.VISIT_NOT_ASSIGNED),
])
def test_completion_requires_start(j, ok, code):
    assert vx.evaluate_complete(j)[:2] == (ok, code)


def test_describe_for_read_api():
    d = vx.describe(job(), at("2026-12-15T16:00:00Z"))
    assert d["start_available_at"] == "2026-12-15T15:30:00Z" and d["window_end_at"] == "2026-12-15T20:30:00Z"
    assert d["start_available_label"] == "Tue, Dec 15 at 10:30 AM"
    assert d["can_start"] is True and d["late"] is False and d["can_complete"] is False
    d2 = vx.describe(job(), at("2026-12-14T16:00:00Z"))
    assert d2["can_start"] is False and d2["start_blocked_reason"] == vx.VISIT_NOT_YET_STARTABLE
    assert d["start_deadline_at"] == "2026-12-16T05:00:00Z"
    assert d["in_progress"] is False and d["late_start"] is False and d["started_label"] is None
    assert d["cancellation_pending"] is False
    d3 = vx.describe(job(), at("2026-12-15T16:00:00Z"), parent_status="CANCELLATION_REQUESTED")
    assert d3["can_start"] is False and d3["cancellation_pending"] is True
    assert d3["start_blocked_reason"] == vx.VISIT_CANCELLATION_PENDING
    d4 = vx.describe(job(started_at="2026-12-15T16:00:00+00:00", start_timing="LATE"),
                     at("2026-12-15T16:30:00Z"), parent_status="CANCELLATION_REQUESTED")
    assert d4["in_progress"] is True and d4["late_start"] is True and d4["can_complete"] is True
    assert d4["started_label"] == "Tue, Dec 15 at 11:00 AM"
    d5 = vx.describe(job(status="COMPLETED", started_at="2026-12-15T16:00:00+00:00",
                         completed_at="2026-12-15T16:30:00+00:00"), at("2026-12-15T17:00:00Z"))
    assert d5["in_progress"] is False


# --- integration: real admin handler on moto ----------------------------------------------------

def _event(path, body, role="staff", email=STAFF, company=TENANT, method="POST"):
    return {"httpMethod": method, "path": path, "pathParameters": {}, "queryStringParameters": {},
            "body": json.dumps(body) if body is not None else None,
            "requestContext": {"authorizer": {"claims": {"email": email, "custom:company_id": company,
                                                         "cognito:groups": role}}}}


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("TENANT_RESOLUTION_MODE", "multi")
    with mock_aws():
        t = boto3.resource("dynamodb", region_name="us-east-1").create_table(
            TableName="b2", KeySchema=[{"AttributeName": "PK", "KeyType": "HASH"}, {"AttributeName": "SK", "KeyType": "RANGE"}],
            AttributeDefinitions=[{"AttributeName": k, "AttributeType": "S"} for k in ("PK", "SK")],
            BillingMode="PAY_PER_REQUEST")
        clock = {"now": at("2026-12-15T16:00:00Z")}
        with patch("common.db.table", t), patch("handlers.admin_handler.table", t), \
                patch("common.entitlement.require_active_tenant", return_value=None), \
                patch("handlers.admin_handler.log_action") as audit, \
                patch("common.visit_execution.utc_now", side_effect=lambda: clock["now"]):
            def seed(*jobs, parent_status="ASSIGNED"):
                t.put_item(Item={"PK": f"REQ#{REQ}", "SK": f"CLIENT#{CLIENT}", "company_id": TENANT, "request_id": REQ,
                                 "client_id": CLIENT, "status": parent_status, "worker_id": STAFF,
                                 "job_ids": [j["PK"][4:] for j in jobs]})
                for j in jobs:
                    t.put_item(Item=j)
            def get(job_id):
                return t.get_item(Key={"PK": f"JOB#{job_id}", "SK": f"REQ#{REQ}"}, ConsistentRead=True)["Item"]
            def parent():
                return t.get_item(Key={"PK": f"REQ#{REQ}", "SK": f"CLIENT#{CLIENT}"}, ConsistentRead=True)["Item"]
            yield type("Env", (), dict(table=t, seed=staticmethod(seed), get=staticmethod(get),
                                       parent=staticmethod(parent), clock=clock, audit=audit))


def start(job_id="j1", **kw):
    return admin_handler(_event("/admin/job/start", {"job_id": job_id, "request_id": REQ}, **kw), None)


def complete(job_id="j1", notes="", **kw):
    return admin_handler(_event("/admin/job/complete", {"job_id": job_id, "request_id": REQ, "visit_notes": notes}, **kw), None)


def body(r):
    return json.loads(r["body"])


def test_future_start_is_refused_and_nothing_written(env):
    env.seed(job(occurrence_date="2026-12-16"))
    before = env.get("j1")
    r = start()
    assert r["statusCode"] == 409 and body(r)["code"] == vx.VISIT_NOT_YET_STARTABLE
    assert "Wed, Dec 16 at 10:30 AM" in body(r)["error"]
    assert env.get("j1") == before


def test_on_time_start_then_complete_preserves_timestamps_and_audit(env):
    env.seed(job())
    r = start()
    assert r["statusCode"] == 200 and body(r)["start_timing"] == vx.START_ON_TIME and "warning" not in body(r)
    started = env.get("j1")
    assert started["started_at"] == "2026-12-15T16:00:00+00:00" and started["start_timing"] == "ON_TIME"
    assert started["status"] == "ASSIGNED"
    env.clock["now"] = at("2026-12-15T16:25:00Z")
    r = complete(notes="All good")
    assert r["statusCode"] == 200 and body(r)["status"] == "COMPLETED"
    done = env.get("j1")
    assert done["started_at"] == "2026-12-15T16:00:00+00:00"
    assert done["completed_at"] == "2026-12-15T16:25:00+00:00"
    assert done["visit_notes"] == "All good"
    actions = [a["action"] for a in done["audit_log"]]
    assert actions == ["WORKER_ASSIGNED", "JOB_STARTED", "JOB_COMPLETED"]
    assert done["audit_log"][2]["started_at"] == "2026-12-15T16:00:00+00:00"
    assert env.parent()["status"] == "COMPLETED" and int(env.parent()["completed_count"]) == 1


def test_late_start_is_allowed_with_a_warning(env):
    env.seed(job())
    env.clock["now"] = at("2026-12-15T21:00:00Z")    # 16:00 EST, window ended 15:30
    r = start()
    assert r["statusCode"] == 200 and body(r)["start_timing"] == vx.START_LATE
    assert "ended Tue, Dec 15 at 3:30 PM" in body(r)["warning"]
    assert env.get("j1")["start_timing"] == "LATE"
    assert env.get("j1")["audit_log"][-1]["start_timing"] == "LATE"


def test_completion_without_start_is_refused(env):
    env.seed(job())
    r = complete()
    assert r["statusCode"] == 409 and body(r)["code"] == vx.VISIT_NOT_STARTED
    assert env.get("j1")["status"] == "ASSIGNED" and "completed_at" not in env.get("j1")


def test_duplicate_start_and_complete_are_idempotent(env):
    env.seed(job())
    first = body(start())
    replay = body(start())
    assert replay["idempotent_replay"] is True and replay["started_at"] == first["started_at"]
    assert [a["action"] for a in env.get("j1")["audit_log"]].count("JOB_STARTED") == 1
    assert complete()["statusCode"] == 200
    again = complete()
    assert again["statusCode"] == 200 and body(again)["message"] == "Already completed"
    assert [a["action"] for a in env.get("j1")["audit_log"]].count("JOB_COMPLETED") == 1
    r = start()
    assert r["statusCode"] == 409 and body(r)["code"] == vx.VISIT_ALREADY_COMPLETED


def test_concurrent_complete_writes_once_and_counts_once(env):
    env.seed(job(started_at="2026-12-15T16:00:00+00:00"))
    from common.db import get_item as real_get
    stale = env.get("j1")
    fired = {"done": False}

    def racing_get(pk, sk):
        if pk == "JOB#j1" and not fired["done"]:
            fired["done"] = True
            snapshot = dict(stale)
            assert complete()["statusCode"] == 200       # competitor completes first
            return snapshot
        return real_get(pk, sk)

    with patch("handlers.admin_handler.get_item", side_effect=racing_get):
        loser = complete()
    assert loser["statusCode"] == 200 and body(loser)["idempotent_replay"] is True
    assert [a["action"] for a in env.get("j1")["audit_log"]].count("JOB_COMPLETED") == 1
    assert int(env.parent()["completed_count"]) == 1


def test_concurrent_start_loser_replays_winner(env):
    env.seed(job())
    from common.db import get_item as real_get
    stale = env.get("j1")
    fired = {"done": False}

    def racing_get(pk, sk):
        if pk == "JOB#j1" and not fired["done"]:
            fired["done"] = True
            snapshot = dict(stale)
            assert start()["statusCode"] == 200
            return snapshot
        return real_get(pk, sk)

    with patch("handlers.admin_handler.get_item", side_effect=racing_get):
        loser = start()
    assert loser["statusCode"] == 200 and body(loser)["idempotent_replay"] is True
    assert [a["action"] for a in env.get("j1")["audit_log"]].count("JOB_STARTED") == 1


@pytest.mark.parametrize("status, code", [("CANCELLED", vx.VISIT_CANCELLED), ("COMPLETED", vx.VISIT_ALREADY_COMPLETED)])
def test_cancelled_and_completed_visits_cannot_start(env, status, code):
    env.seed(job(status=status))
    before = env.get("j1")
    r = start()
    assert r["statusCode"] == 409 and body(r)["code"] == code
    assert env.get("j1") == before


def test_cancelled_visit_cannot_complete(env):
    env.seed(job(status="CANCELLED", started_at="2026-12-15T16:00:00+00:00"))
    r = complete()
    assert r["statusCode"] == 409 and body(r)["code"] == vx.VISIT_CANCELLED


def test_multi_day_booking_exact_visit_selection(env):
    env.seed(job("d15", occurrence_date="2026-12-15"), job("d16", occurrence_date="2026-12-16"))
    assert start("d16")["statusCode"] == 409
    assert "started_at" not in env.get("d16")
    assert start("d15")["statusCode"] == 200
    assert "started_at" in env.get("d15") and "started_at" not in env.get("d16")
    env.clock["now"] = at("2026-12-16T16:00:00Z")
    assert start("d16")["statusCode"] == 200


def test_multiple_visits_same_date_only_eligible_window_starts(env):
    env.seed(*[job(w, service_type="CHECK_IN", occurrence_window=w) for w in ("MORNING", "MIDDAY", "EVENING")])
    assert body(start("MORNING"))["start_timing"] == vx.START_LATE
    assert body(start("MIDDAY"))["start_timing"] == vx.START_ON_TIME
    assert start("EVENING")["statusCode"] == 409


def test_role_and_tenant_isolation_unchanged(env):
    env.seed(job(worker_id="other@example.com"))
    assert start()["statusCode"] == 403
    assert complete()["statusCode"] == 403
    assert start(role="client", email="c@example.com")["statusCode"] == 403
    assert start(role="admin", email="a@example.com", company="test_tenant_alpha")["statusCode"] == 403
    assert "started_at" not in env.get("j1")
    assert start(role="owner", email="o@example.com")["statusCode"] == 200


def test_read_api_exposes_execution_state(env):
    env.seed(job("d15", occurrence_date="2026-12-15"), job("d16", occurrence_date="2026-12-16"))
    ev = _event(f"/admin/requests/{REQ}", None, role="admin", email="a@example.com", method="GET")
    ev["pathParameters"] = {"requestId": REQ}; ev["queryStringParameters"] = {"clientId": CLIENT}
    jobs = {j["job_id"]: j for j in body(admin_handler(ev, None))["job_completion_summary"]["jobs"]}
    assert jobs["d15"]["execution"]["can_start"] is True
    assert jobs["d16"]["execution"]["can_start"] is False
    assert jobs["d16"]["execution"]["start_blocked_reason"] == vx.VISIT_NOT_YET_STARTABLE
    assert jobs["d16"]["execution"]["start_available_at"] == "2026-12-16T15:30:00Z"


def test_start_is_refused_while_cancellation_is_pending_and_nothing_written(env):
    env.seed(job(), parent_status="CANCELLATION_REQUESTED")
    before = env.get("j1")
    r = start()
    assert r["statusCode"] == 409 and body(r)["code"] == vx.VISIT_CANCELLATION_PENDING
    assert env.get("j1") == before
    r = start(role="owner", email="o@example.com")
    assert r["statusCode"] == 409 and body(r)["code"] == vx.VISIT_CANCELLATION_PENDING
    assert env.get("j1") == before


def test_started_visit_can_be_completed_while_cancellation_is_pending(env):
    env.seed(job(started_at="2026-12-15T16:00:00+00:00"), parent_status="CANCELLATION_REQUESTED")
    r = complete(notes="Done before the decision")
    assert r["statusCode"] == 200 and body(r)["status"] == "COMPLETED"
    assert env.get("j1")["visit_notes"] == "Done before the decision"
    assert start()["statusCode"] == 409


def test_start_after_the_scheduled_date_is_refused_and_nothing_written(env):
    env.seed(job())
    env.clock["now"] = at("2026-12-16T15:00:00Z")    # next business date
    before = env.get("j1")
    r = start()
    assert r["statusCode"] == 409 and body(r)["code"] == vx.VISIT_START_DATE_PASSED
    assert env.get("j1") == before


def test_start_reads_the_parent_strongly_and_enforces_its_tenant(env):
    env.seed(job())
    p = env.parent()
    p["company_id"] = "test_tenant_alpha"
    env.table.put_item(Item=p)
    r = start()
    assert r["statusCode"] == 403
    assert "started_at" not in env.get("j1")


def test_read_api_reports_cancellation_pending_and_in_progress(env):
    env.seed(job("d15", started_at="2026-12-15T16:00:00+00:00", start_timing="ON_TIME"),
             job("d16", occurrence_date="2026-12-16"), parent_status="CANCELLATION_REQUESTED")
    ev = _event(f"/admin/requests/{REQ}", None, role="admin", email="a@example.com", method="GET")
    ev["pathParameters"] = {"requestId": REQ}; ev["queryStringParameters"] = {"clientId": CLIENT}
    jobs = {j["job_id"]: j for j in body(admin_handler(ev, None))["job_completion_summary"]["jobs"]}
    assert jobs["d15"]["execution"]["in_progress"] is True and jobs["d15"]["execution"]["can_complete"] is True
    assert jobs["d16"]["execution"]["cancellation_pending"] is True
    assert jobs["d16"]["execution"]["can_start"] is False


# --- Finding 1: start and cancellation request are atomic (both orderings) ----------------------

def test_cancellation_request_landing_before_the_start_transaction_aborts_the_start(env):
    """Ordering A: the request commits after the start read the parent but before its write."""
    env.seed(job())
    real = vx.start_visit_transaction

    def competitor_first(*args, **kwargs):
        p = env.parent()
        p["status"] = "CANCELLATION_REQUESTED"
        env.table.put_item(Item=p)
        return real(*args, **kwargs)

    with patch("common.visit_execution.start_visit_transaction", side_effect=competitor_first):
        r = start()
    assert r["statusCode"] == 409 and body(r)["code"] == vx.VISIT_CANCELLATION_PENDING
    j = env.get("j1")
    assert "started_at" not in j and "start_timing" not in j            # no partial write
    assert [a["action"] for a in j["audit_log"]] == ["WORKER_ASSIGNED"]
    assert env.parent()["status"] == "CANCELLATION_REQUESTED"


def test_start_committed_first_then_request_blocks_approval_until_completion(env):
    """Ordering B: start commits, then the request; approval waits for the visit to complete."""
    from handlers import cancellation_handler as ch
    env.seed(job("a"), job("b", occurrence_date="2026-12-16"))
    assert start("a")["statusCode"] == 200
    p = env.parent()
    p["status"] = "CANCELLATION_REQUESTED"
    p[ch.PRIOR_STATUS_ATTR] = "ASSIGNED"
    env.table.put_item(Item=p)
    assert start("b")["statusCode"] == 409                        # no new start while pending
    admin = {"requestContext": {"authorizer": {"claims": {"email": "o@example.com", "custom:company_id": TENANT,
                                                          "cognito:groups": "admin", "email_verified": "true"}}}}
    decision = {"request_id": REQ, "client_id": CLIENT, "decision": "APPROVE"}
    with patch.object(ch, "table", env.table), patch("common.cascade.table", env.table), \
            patch.object(ch, "notify_event") as notify, patch.object(ch, "log_action"), \
            patch.object(ch, "notify_worker"), \
            patch("common.google_calendar.delete_event_detailed", return_value=(True, False, None)) as gcal:
        refused = ch.handle_admin_decision(dict(decision), admin)
        assert refused["statusCode"] == 409 and body(refused)["code"] == ch.CODE_VISIT_IN_PROGRESS
        assert env.parent()["status"] == "CANCELLATION_REQUESTED"
        notify.assert_not_called(); gcal.assert_not_called()
        assert complete("a")["statusCode"] == 200                  # started visit completes while pending
        approved = ch.handle_admin_decision(dict(decision), admin)
    assert approved["statusCode"] == 200 and body(approved)["new_status"] == "CANCELLED"
    a, b2 = env.get("a"), env.get("b")
    assert a["status"] == "COMPLETED" and [x["action"] for x in a["audit_log"]].count("JOB_STARTED") == 1
    assert b2["status"] == "CANCELLED" and "started_at" not in b2


def test_parent_tenant_change_before_the_transaction_aborts_the_start(env):
    env.seed(job())
    real = vx.start_visit_transaction

    def retag_first(*args, **kwargs):
        p = env.parent()
        p["company_id"] = "test_tenant_alpha"
        env.table.put_item(Item=p)
        return real(*args, **kwargs)

    with patch("common.visit_execution.start_visit_transaction", side_effect=retag_first):
        r = start()
    assert r["statusCode"] in (403, 409)
    assert "started_at" not in env.get("j1")


def test_completing_the_last_visit_never_overwrites_a_pending_cancellation(env):
    env.seed(job("a", started_at="2026-12-15T15:40:00+00:00"), job("b", started_at="2026-12-15T15:45:00+00:00"),
             parent_status="CANCELLATION_REQUESTED")
    assert complete("a")["statusCode"] == 200
    assert complete("b")["statusCode"] == 200
    p = env.parent()
    assert p["status"] == "CANCELLATION_REQUESTED" and int(p["completed_count"]) == 2
    assert "completed_at" not in p


def test_rollup_status_write_loses_to_a_concurrent_parent_change(env):
    env.seed(job("a", started_at="2026-12-15T15:40:00+00:00"))
    from common.db import get_item as real_get
    fired = {"done": False}

    def racing_get(pk, sk):
        item = real_get(pk, sk)
        if pk.startswith("REQ#") and not fired["done"]:
            fired["done"] = True
            p = env.parent()
            p["status"] = "CANCELLATION_REQUESTED"       # a request lands after the rollup read
            env.table.put_item(Item=p)
        return item

    with patch("handlers.admin_handler.get_item", side_effect=racing_get):
        assert complete("a")["statusCode"] == 200
    p = env.parent()
    assert p["status"] == "CANCELLATION_REQUESTED" and int(p["completed_count"]) == 1
    assert env.get("a")["status"] == "COMPLETED"


def test_start_without_a_verifiable_parent_fails_closed(env):
    env.seed(job())
    env.table.delete_item(Key={"PK": f"REQ#{REQ}", "SK": f"CLIENT#{CLIENT}"})
    r = start()
    assert r["statusCode"] == 409 and body(r)["code"] == vx.VISIT_BOOKING_UNKNOWN
    assert "started_at" not in env.get("j1")
    env.seed(job("j2", client_id=None))
    r = start("j2")
    assert r["statusCode"] == 409 and body(r)["code"] == vx.VISIT_BOOKING_UNKNOWN


# --- Finding 3: exclusive start deadline, DST and completion across midnight ---------------------

@pytest.mark.parametrize("j, deadline", [
    (job(), "2026-12-16T05:00:00Z"),                                                  # MIDDAY, EST
    (job(occurrence_date="2026-03-08", occurrence_window="MORNING"), "2026-03-09T04:00:00Z"),   # DST starts
    (job(occurrence_date="2026-11-01", occurrence_window="EVENING"), "2026-11-02T05:00:00Z"),   # DST ends
    (job(service_type="OVERNIGHT", occurrence_window=None, occurrence_date="2026-12-20"), "2026-12-21T12:00:00Z"),
    (job(service_type="OVERNIGHT", occurrence_window=None, occurrence_date="2026-03-07"), "2026-03-08T11:00:00Z"),
])
def test_start_deadline_is_exclusive_before_at_and_after(j, deadline):
    from datetime import timedelta
    dl = at(deadline)
    assert vx.start_deadline(vx.visit_schedule(j)) == dl
    assert vx.evaluate_start(j, dl - timedelta(seconds=1))[0] is True
    assert vx.evaluate_start(j, dl)[1] == vx.VISIT_START_DATE_PASSED
    assert vx.evaluate_start(j, dl + timedelta(seconds=1))[1] == vx.VISIT_START_DATE_PASSED


def test_a_started_visit_can_complete_after_midnight(env):
    env.seed(job())
    env.clock["now"] = at("2026-12-16T04:00:00Z")      # 23:00 EST on the visit date: late start
    assert body(start())["start_timing"] == vx.START_LATE
    env.clock["now"] = at("2026-12-16T06:00:00Z")      # 01:00 EST the next day
    r = complete()
    assert r["statusCode"] == 200 and env.get("j1")["completed_at"] == "2026-12-16T06:00:00+00:00"


# --- Finding 4: malformed modern schedules never expand to a whole day ---------------------------

@pytest.mark.parametrize("extra", [
    {"occurrence_window": None},                              # WALK_20MIN requires a window
    {"occurrence_window": ""},
    {"occurrence_window": "LUNCH"},                           # unrecognized window id
    {"occurrence_window": 5},
    {"service_type": "CHECK_IN", "occurrence_window": None},
    {"service_type": "OVERNIGHT", "occurrence_window": None, "canonical_fixed_start_time": "25:00"},
    {"service_type": "MYSTERY", "occurrence_window": "LUNCH"},
])
def test_malformed_modern_schedules_are_unknown(extra):
    j = job(**extra)
    assert vx.visit_schedule(j) is None
    assert vx.evaluate_start(j, at("2026-12-15T16:00:00Z"))[1] == vx.VISIT_SCHEDULE_UNKNOWN


@pytest.mark.parametrize("extra, kind", [
    ({"service_type": "WALK_30MIN", "occurrence_window": None}, "date"),     # legacy service
    ({"service_type": "PET_SITTING", "occurrence_window": None}, "date"),
    ({"occurrence_window": "ANYTIME"}, "date"),                             # legacy flexible window
    ({"service_type": "MYSTERY", "occurrence_window": None}, "date"),       # unknown historical service
    ({"service_type": "OVERNIGHT", "occurrence_window": None}, "fixed"),    # configured fixed times
    ({"service_type": "CHECK_IN", "occurrence_window": "EVENING"}, "window"),
])
def test_genuine_legacy_flexible_and_configured_schedules(extra, kind):
    assert vx.visit_schedule(job(**extra))["kind"] == kind


# --- Finding 5: MIDDAY execution follows the shared service contract (10:30-15:30 Eastern) ------

@pytest.mark.parametrize("now, allowed, code, timing, late", [
    ("2026-12-15T15:00:00Z", False, vx.VISIT_NOT_YET_STARTABLE, None, False),   # 10:00 EST
    ("2026-12-15T15:30:00Z", True, None, vx.START_ON_TIME, False),             # 10:30
    ("2026-12-15T19:00:00Z", True, None, vx.START_ON_TIME, False),             # 14:00
    ("2026-12-15T20:30:00Z", True, None, vx.START_LATE, True),                 # 15:30 -> Late start
])
def test_midday_execution_times_against_the_shared_contract(now, allowed, code, timing, late):
    ok, c, _m, t, _s = vx.evaluate_start(job(), at(now))
    assert (ok, c, t) == (allowed, code, timing)
    assert vx.describe(job(), at(now))["late"] is late


def test_web_and_mobile_ui_fixture_matches_backend_rules():
    """The shared UI fixture (used by the web and mobile helper tests) must agree with the backend."""
    import pathlib
    fx = json.loads((pathlib.Path(__file__).resolve().parents[2] / "shared" / "fixtures" /
                     "visit-execution-ui-cases.json").read_text(encoding="utf-8"))
    for case in fx["cases"]:
        src = case["backend_job"]
        if src is None:
            continue
        d = vx.describe(src, at(case["now"]), parent_status=case.get("parent_status"))
        assert case["job"]["execution"]["start_available_at"] == d["start_available_at"], case["name"]
        assert case["job"]["execution"]["window_end_at"] == d["window_end_at"], case["name"]
        assert case["job"]["execution"]["start_deadline_at"] == d["start_deadline_at"], case["name"]
        assert bool(case["job"]["execution"].get("cancellation_pending")) == d["cancellation_pending"], case["name"]
        if "started_at" in src:
            assert case["job"].get("started_at") == src["started_at"], case["name"]
        assert case["expected"]["canStart"] == (d["can_start"]), case["name"]
        assert case["expected"]["canComplete"] == d["can_complete"], case["name"]
