"""N1 (direct paths): direct cancellation via admin bulk and review, #112 recovery, a single visit
cancelled through admin bulk and the review legacy path. Real handlers and the real booking
transition on moto (fixture of test_b2_cascade_safeguards); notify_event is mocked.
"""
import os
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'backend'))
sys.path.insert(0, os.path.dirname(__file__))
from test_b2_cascade_safeguards import env, PATHS, notices, claims_event  # noqa: E402,F401


def _direct_jobs(env, key):
    env.seed(key, jobs=[('a', 'COMPLETED', {'completed_at': '2030-01-01T16:00:00+00:00', 'occurrence_date': '2030-01-01'}),
                        ('b', 'ASSIGNED', {'occurrence_date': '2030-01-02'}),
                        ('c', 'CANCELLED', {'occurrence_date': '2030-01-03'})])


@pytest.mark.parametrize('path', PATHS)
def test_direct_cancellation_lists_only_its_own_visits(env, path):
    _direct_jobs(env, 'D1')
    assert env.act(path, 'D1', 'CANCELLED')['statusCode'] == 200
    sent = notices(env, path)
    assert len(sent) == 1
    assert sent[0].args[1]['cancellation_summary'] == {'scope': 'PARTIAL', 'source': 'DIRECT',
                                                       'cancelled_dates': ['2030-01-02'], 'completed_count': 1}
    assert env.job('a', 'D1')['status'] == 'COMPLETED'


@pytest.mark.parametrize('path', PATHS)
def test_direct_recovery_omits_dates(env, path):
    _direct_jobs(env, 'D2')
    env.act(path, 'D2', 'CANCELLED')
    m = env.side.rv_notify if path == 'review' else env.side.ah_notify
    m.reset_mock()
    env.act(path, 'D2', 'CANCELLED')                           # repeat -> #112 recovery
    sent = notices(env, path)
    assert len(sent) == 1 and sent[0].args[1]['cancellation_summary']['scope'] == 'UNKNOWN'
    assert sent[0].args[1]['cancellation_request_id'].startswith('direct-')   # same claim key


def test_bulk_single_visit_cancellation_names_only_that_visit(env):
    from handlers import admin_handler as ah
    env.seed('D3', jobs=[('a', 'ASSIGNED', {'occurrence_date': '2030-01-01'}),
                                 ('b', 'ASSIGNED', {'occurrence_date': '2030-01-02'})])
    res = ah.handler(claims_event('/admin/requests', {'action': 'CANCELLED',
                                                       'records': [{'PK': 'JOB#b', 'SK': 'REQ#D3'}]}), None)
    assert res['statusCode'] == 200
    sent = notices(env, 'bulk')
    assert len(sent) == 1
    assert sent[0].args[1]['cancellation_summary'] == {'scope': 'VISIT', 'source': 'VISIT',
                                                       'cancelled_dates': ['2030-01-02'], 'completed_count': 0}


def test_review_legacy_cancellation_notice_is_neutral():
    from handlers import review_handler as rv
    with patch.object(rv, 'notify_event') as notify:
        rv.handle_notifications(rv.WorkflowType.VISIT_BOOKING, 'ASSIGNED', 'CANCELLED',
                                {'request_id': 'r', 'selected_dates': ['2030-01-01']}, {})
    assert notify.call_args.args[1]['cancellation_summary']['scope'] == 'UNKNOWN'


def test_a_recovery_re_run_never_lists_dates_even_if_given_a_plan():
    from common import booking_transition as bt
    plan = {'kind': 'CANCEL', 'parent': {}, 'foreign': [], 'jobs': {'b': {'occurrence_date': '2030-01-02'}},
            'updates': ['b'], 'preserved': [], 'unchanged': []}
    notify = __import__('unittest.mock', fromlist=['MagicMock']).MagicMock(return_value={'success': True})
    with patch('handlers.cancellation_handler.cleanup_cancelled_booking_calendar', return_value=''):
        bt.direct_cancel_followups({'request_id': 'r', 'status': 'CANCELLED'}, 'r', 'c', 'd-1', notify,
                                   recovery=True, plan=plan)
        assert notify.call_args.args[1]['cancellation_summary']['scope'] == 'UNKNOWN'
        notify.reset_mock()
        bt.direct_cancel_followups({'request_id': 'r', 'status': 'CANCELLED'}, 'r', 'c', 'd-1', notify, plan=plan)
        assert notify.call_args.args[1]['cancellation_summary']['cancelled_dates'] == ['2030-01-02']
