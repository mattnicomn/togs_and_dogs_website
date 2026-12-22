"""B2 contract: "In Progress" is a projection, never a persisted visit status.

A started visit keeps its stored status ASSIGNED and records ``started_at`` (Start never writes
``status``; Complete requires status ASSIGNED + started_at). These tests pin that no backend writer
can persist ``IN_PROGRESS``, and that a legacy record already stored as ``IN_PROGRESS`` fails
closed instead of being treated as cancellable or as a normal assigned visit.
"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'backend'))
sys.path.insert(0, os.path.dirname(__file__))

from common import booking_transition as bt  # noqa: E402
from common import visit_reads as vr  # noqa: E402
from common.cascade import REQ_TO_JOB_STATUS_MAP  # noqa: E402
from common.status import JOB_TRANSITIONS, REQUEST_TRANSITIONS, JobStatus, RequestStatus  # noqa: E402
from handlers import cancellation_handler as ch  # noqa: E402
from handlers import admin_handler as ah  # noqa: E402
from test_b2_cascade_safeguards import env, claims_event, refused_code, snapshot, PATHS, STARTED  # noqa: E402,F401

IP = 'IN_PROGRESS'


# --- the status vocabularies writers validate against ---------------------------------------------

def test_no_status_enum_or_transition_table_contains_in_progress():
    assert IP not in {s.value for s in JobStatus} | {s.value for s in RequestStatus}
    assert IP not in JOB_TRANSITIONS and IP not in REQUEST_TRANSITIONS
    assert all(IP not in targets for targets in JOB_TRANSITIONS.values())
    assert all(IP not in targets for targets in REQUEST_TRANSITIONS.values())


def test_no_request_status_cascades_to_an_in_progress_visit():
    req_statuses = set(REQUEST_TRANSITIONS) | {t for ts in REQUEST_TRANSITIONS.values() for t in ts}
    assert all(REQ_TO_JOB_STATUS_MAP.get(s, s) != IP for s in req_statuses)
    assert IP not in REQ_TO_JOB_STATUS_MAP.values()


def test_a_cancellation_never_restores_in_progress():
    assert IP not in ch.RESTORABLE_PRIOR_STATUSES


# --- handlers refuse IN_PROGRESS as a target status -----------------------------------------------

@pytest.mark.parametrize('pk,sk', [('JOB#a', 'REQ#I1'), ('REQ#I1', 'CLIENT#client-1')])
def test_admin_bulk_refuses_in_progress_and_writes_nothing(env, pk, sk):
    env.seed('I1', jobs=[('a', 'ASSIGNED', {'started_at': STARTED})])
    before = snapshot(env, 'I1', ['a'])
    res = ah.handler(claims_event('/admin/requests', {'action': IP, 'records': [{'PK': pk, 'SK': sk}]}), None)
    assert res['statusCode'] == 400
    assert snapshot(env, 'I1', ['a']) == before


def test_review_refuses_in_progress_and_writes_nothing(env):
    env.seed('I2', jobs=[('a', 'ASSIGNED', {'started_at': STARTED})])
    before = snapshot(env, 'I2', ['a'])
    res = env.act('review', 'I2', IP)
    assert res['statusCode'] == 400
    assert snapshot(env, 'I2', ['a']) == before


# --- projection vs persisted status -----------------------------------------------------------------

def test_execution_state_projects_in_progress_only_from_started_at():
    assert vr.execution_state({'status': 'ASSIGNED', 'started_at': STARTED}) == IP
    assert vr.execution_state({'status': 'ASSIGNED'}) == 'NOT_STARTED'
    # A legacy record persisted as IN_PROGRESS is not a known lifecycle: shown as unknown, never
    # as not-started (it would otherwise be offered Start) or as a normal in-progress visit.
    assert vr.execution_state({'status': IP}) == 'UNKNOWN'
    assert vr.execution_state({'status': IP, 'started_at': STARTED}) == 'UNKNOWN'


@pytest.mark.parametrize('path', PATHS)
def test_a_booking_change_refuses_a_legacy_in_progress_visit(env, path):
    env.seed('I3', jobs=[('a', IP, {'google_event_id': 'evt-a'})])
    before = snapshot(env, 'I3', ['a'])
    res = env.act(path, 'I3', 'CANCELLED')
    assert refused_code(path, res) == bt.CODE_STATE_UNKNOWN
    assert snapshot(env, 'I3', ['a']) == before
