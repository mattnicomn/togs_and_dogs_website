"""B1B integration: the REAL cancellation handler + REAL common.cascade on moto.

No cascade mock: every case asserts the persisted JOB record, the calendar delete calls,
the stored event ids, the warnings and the audit outcome after an actual APPROVE.
External providers (Google Calendar, Postmark, SNS, audit sink) are mocked by the shared
fixture of test_cancellation_decision_safety.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'backend'))
sys.path.insert(0, os.path.dirname(__file__))

from test_cancellation_decision_safety import (  # noqa: E402,F401
    env, decide, admin_event, body_of, CLIENT, TENANT, OTHER_TENANT, MISSING)

ABSENT = object()


def _seed(env, key, job_status=ABSENT, job_company=TENANT, parent_company=TENANT,
          parent_event='evt-parent', **job_extra):
    env.seed(key, status='CANCELLATION_REQUESTED', prior='ASSIGNED', company=parent_company,
             google_event_id=parent_event, jobs=[('j1', 'ASSIGNED', 'w1')])
    job = env.job('j1', key)
    if job_status is ABSENT:
        job.pop('status', None)
    else:
        job['status'] = job_status
    if job_company is ABSENT:
        job.pop('company_id', None)
    else:
        job['company_id'] = job_company
    job['google_event_id'] = 'evt-visit'
    job['updated_at'] = '2026-01-01T00:00:00+00:00'
    job.update(job_extra)
    env.table.put_item(Item=job)
    return dict(job)


def _approve(env, key, company=TENANT):
    env.notify.return_value = {'success': True, 'message': 'Email sent.'}
    res = decide(key, 'APPROVE', event=admin_event(company=company))
    assert res['statusCode'] == 200
    assert env.req(key)['status'] == 'CANCELLED'
    b = body_of(res)
    return b, {w['code'] for w in b['warnings']}


def _deleted(env):
    return [c.args[0] for c in env.gcal.call_args_list]


def _audited_approve(env):
    actions = [c.args[1] for c in env.audit.call_args_list]
    assert actions.count('CANCEL_DECISION_APPROVE') == 1


@pytest.mark.parametrize("job_status", [ABSENT, '', 'WEIRD', 'ARCHIVED', 'DELETED'])
def test_unverifiable_or_ineligible_visit_is_preserved_by_real_cascade(env, job_status):
    before = _seed(env, 'i1', job_status=job_status)
    b, codes = _approve(env, 'i1')
    after = env.job('j1', 'i1')
    assert after == before                                  # record untouched (no status, no updated_at)
    assert _deleted(env) == []                              # neither visit nor parent event removed
    assert env.req('i1')['google_event_id'] == 'evt-parent'
    assert {'JOB_NOT_CANCELLABLE', 'CALENDAR_CLEANUP_SKIPPED'} <= codes
    _audited_approve(env)


@pytest.mark.parametrize("job_status", ['ASSIGNED', 'JOB_CREATED', 'APPROVED'])
def test_cancellable_visit_is_cancelled_and_its_event_removed(env, job_status):
    _seed(env, 'i2', job_status=job_status)
    b, codes = _approve(env, 'i2')
    after = env.job('j1', 'i2')
    assert after['status'] == 'CANCELLED'
    assert 'google_event_id' not in after
    assert sorted(_deleted(env)) == ['evt-parent', 'evt-visit']
    assert 'google_event_id' not in env.req('i2')
    assert b['warnings'] == []
    _audited_approve(env)


def test_already_cancelled_visit_is_not_rewritten_and_event_removed(env):
    before = _seed(env, 'i3', job_status='CANCELLED')
    b, codes = _approve(env, 'i3')
    after = env.job('j1', 'i3')
    assert after['status'] == 'CANCELLED'
    assert after['updated_at'] == before['updated_at']      # no redundant write
    assert sorted(_deleted(env)) == ['evt-parent', 'evt-visit']
    assert b['warnings'] == []


@pytest.mark.parametrize("extra", [{'job_status': 'COMPLETED'},
                                   {'job_status': 'ASSIGNED', 'completed_at': '2026-12-15T03:00:57+00:00'}])
def test_completed_visit_history_and_event_preserved(env, extra):
    before = _seed(env, 'i4', visit_notes='done', **extra)
    b, codes = _approve(env, 'i4')
    after = env.job('j1', 'i4')
    assert after['status'] == before['status']
    assert after.get('completed_at') == before.get('completed_at')
    assert after['visit_notes'] == 'done' and after['google_event_id'] == 'evt-visit'
    assert _deleted(env) == []                              # parent kept beside a completed visit
    assert env.req('i4')['google_event_id'] == 'evt-parent'


def test_foreign_tenant_child_is_never_mutated(env):
    before = _seed(env, 'i5', job_status='ASSIGNED', job_company=OTHER_TENANT)
    b, codes = _approve(env, 'i5')
    assert env.job('j1', 'i5') == before
    assert 'evt-visit' not in _deleted(env)
    assert {'JOB_TENANT_MISMATCH', 'CALENDAR_TENANT_MISMATCH'} <= codes
    for c in env.gcal.call_args_list:
        assert c.kwargs.get('company_id') == TENANT


@pytest.mark.parametrize("job_company", [None, ''])
def test_null_or_empty_tagged_child_is_not_owned(env, job_company):
    from unittest.mock import patch
    from handlers import cancellation_handler as ch
    before = _seed(env, 'i6', job_status='ASSIGNED', job_company=job_company)
    # B2: an unresolved child tenant tag refuses the APPROVE before any change.
    refused = decide('i6', 'APPROVE', event=admin_event())
    assert refused['statusCode'] == 409
    assert body_of(refused)['code'] == ch.CODE_VISIT_STATE_UNKNOWN
    assert env.req('i6')['status'] == 'CANCELLATION_REQUESTED'
    assert env.job('j1', 'i6') == before and _deleted(env) == []
    env.notify.assert_not_called()
    # If the tag became unresolved after the guard read (guard bypassed), the real cascade
    # still never mutates the record.
    with patch.object(ch, '_visits_in_progress', return_value=[]):
        b, codes = _approve(env, 'i6')
    assert env.job('j1', 'i6') == before
    assert 'evt-visit' not in _deleted(env)
    assert 'JOB_TENANT_MISMATCH' in codes


def test_untagged_child_belongs_only_to_primary_tenant(env):
    _seed(env, 'i7', job_status='ASSIGNED', job_company=ABSENT)
    b, codes = _approve(env, 'i7')
    after = env.job('j1', 'i7')
    assert after['status'] == 'CANCELLED' and 'company_id' not in after
    assert sorted(_deleted(env)) == ['evt-parent', 'evt-visit']


def test_untagged_child_of_non_primary_tenant_is_not_owned(env):
    before = _seed(env, 'i8', job_status='ASSIGNED', job_company=ABSENT, parent_company=OTHER_TENANT)
    b, codes = _approve(env, 'i8', company=OTHER_TENANT)
    assert env.job('j1', 'i8') == before
    assert 'evt-visit' not in _deleted(env)
    assert 'JOB_TENANT_MISMATCH' in codes


def test_reconciliation_after_cancellable_state_restored(env):
    """A visit preserved as unverifiable is cancelled by a later replay once its record
    holds a verifiable cancellable status; completed history is never touched."""
    _seed(env, 'i9', job_status='WEIRD')
    _approve(env, 'i9')
    job = env.job('j1', 'i9')
    job['status'] = 'ASSIGNED'
    env.table.put_item(Item=job)
    replay = body_of(decide('i9', 'APPROVE'))
    assert replay['idempotent_replay'] is True and replay['warnings'] == []
    assert env.job('j1', 'i9')['status'] == 'CANCELLED'
    assert sorted(_deleted(env)) == ['evt-parent', 'evt-visit']
