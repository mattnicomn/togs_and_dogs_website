"""B2: start / complete / cancellation APPROVE ordering on the real handlers (moto).

Complements test_b2_visit_execution_rules (start vs. cancellation request) with the APPROVE
side: a start attempted while the APPROVE is being decided, completion while a cancellation
is pending, and refused decisions that must leave no partial write, notification or
calendar change.
"""
import os
import sys
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'backend'))
sys.path.insert(0, os.path.dirname(__file__))

from handlers import cancellation_handler as ch  # noqa: E402
from test_b2_visit_execution_rules import (  # noqa: E402,F401
    env, job, start, complete, body, REQ, CLIENT, TENANT)

ADMIN = {"requestContext": {"authorizer": {"claims": {
    "email": "o@example.com", "custom:company_id": TENANT, "cognito:groups": "admin",
    "email_verified": "true"}}}}


def _pend(env):
    p = env.parent()
    p["status"] = "CANCELLATION_REQUESTED"
    p[ch.PRIOR_STATUS_ATTR] = "ASSIGNED"
    env.table.put_item(Item=p)


class _Effects:
    def __init__(self, env):
        self.env = env

    def __enter__(self):
        self._ps = [patch.object(ch, "table", self.env.table), patch("common.cascade.table", self.env.table),
                    patch.object(ch, "notify_event"), patch.object(ch, "log_action"),
                    patch.object(ch, "notify_worker"),
                    patch("common.google_calendar.delete_event_detailed", return_value=(True, False, None)),
                    patch.object(self.env.table, "update_item", wraps=self.env.table.update_item),
                    patch.object(self.env.table, "put_item", wraps=self.env.table.put_item)]
        (_, _, self.notify, self.audit, self.sms, self.gcal, self.update, self.put) = [p.start() for p in self._ps]
        return self

    def __exit__(self, *exc):
        for p in reversed(self._ps):
            p.stop()

    def decide(self):
        return ch.handle_admin_decision({"request_id": REQ, "client_id": CLIENT, "decision": "APPROVE"}, ADMIN)


def test_start_attempted_while_the_approval_is_decided_is_refused(env):
    """Ordering C: a start lands between the APPROVE guard read and its decision write."""
    env.seed(job("a"), job("b"))
    _pend(env)
    real_guard = ch._visits_in_progress
    seen = {}

    def guard_then_start(item, request_id):
        found = real_guard(item, request_id)
        seen["start"] = start("b")
        return found

    with _Effects(env) as fx, patch.object(ch, "_visits_in_progress", side_effect=guard_then_start):
        res = fx.decide()
    assert seen["start"]["statusCode"] == 409
    assert body(seen["start"])["code"] == "VISIT_CANCELLATION_PENDING"
    assert res["statusCode"] == 200 and body(res)["new_status"] == "CANCELLED"
    for jid in ("a", "b"):
        j = env.get(jid)
        assert j["status"] == "CANCELLED" and "started_at" not in j


def test_refused_approval_while_in_progress_writes_nothing_anywhere(env):
    env.seed(job("a", google_event_id="evt-a"), job("b", google_event_id="evt-b"))
    assert start("a")["statusCode"] == 200
    _pend(env)
    before = (env.parent(), env.get("a"), env.get("b"))
    with _Effects(env) as fx:
        res = fx.decide()
        assert res["statusCode"] == 409 and body(res)["code"] == ch.CODE_VISIT_IN_PROGRESS
        fx.update.assert_not_called()
        fx.put.assert_not_called()
        fx.notify.assert_not_called()
        fx.audit.assert_not_called()
        fx.sms.assert_not_called()
        fx.gcal.assert_not_called()
    assert (env.parent(), env.get("a"), env.get("b")) == before


def test_completion_while_pending_then_approval_keeps_the_completed_visit_and_its_event(env):
    env.seed(job("a", google_event_id="evt-a"), job("b", google_event_id="evt-b"))
    assert start("a")["statusCode"] == 200
    _pend(env)
    assert start("b")["statusCode"] == 409                       # no new start while pending
    assert complete("a", notes="all good")["statusCode"] == 200   # started visit completes
    assert env.parent()["status"] == "CANCELLATION_REQUESTED"
    with _Effects(env) as fx:
        res = fx.decide()
        deleted = [c.args[0] for c in fx.gcal.call_args_list]
        assert fx.notify.call_count == 1
    assert res["statusCode"] == 200 and body(res)["new_status"] == "CANCELLED"
    a, b = env.get("a"), env.get("b")
    assert a["status"] == "COMPLETED" and a["google_event_id"] == "evt-a"
    assert b["status"] == "CANCELLED" and "started_at" not in b
    assert "evt-a" not in deleted and deleted == ["evt-b"]


def test_missing_linked_visit_blocks_approval_on_the_real_handlers(env):
    env.seed(job("a"))
    p = env.parent()
    p["job_ids"] = ["a", "never-created"]
    env.table.put_item(Item=p)
    _pend(env)
    before = (env.parent(), env.get("a"))
    with _Effects(env) as fx:
        res = fx.decide()
        assert res["statusCode"] == 409 and body(res)["code"] == ch.CODE_VISIT_STATE_UNKNOWN
        fx.update.assert_not_called()
        fx.notify.assert_not_called()
        fx.gcal.assert_not_called()
    assert (env.parent(), env.get("a")) == before
