"""B1 verifier claim selection (offline, synthetic fixtures only; no AWS, no production data)."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'scripts', 'b1'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'backend'))

import notification_claims as nc  # noqa: E402

T, OTHER = 'tog_and_dogs', 'test_tenant_alpha'
RID = 'req-synthetic-1'
CYCLE = 'cancellation:cyc-synthetic'
START = 1_800_000_000


def claim(rcpt, status='sent', company=T, rid=RID, event='VISIT_CANCELLED', cycle=CYCLE, epoch=START + 10, msg=None, **over):
    item = {'PK': f'NOTIFCLAIM#{company}#{rid}#{event}#{cycle}', 'SK': f'RCPT#{rcpt}', 'entity_type': 'NOTIFICATION_CLAIM',
            'claim_status': status, 'claim_owner': 'owner', 'claimed_epoch': epoch, 'expires_at': epoch + 99,
            'company_id': company, 'request_id': rid, 'event_type': event, 'cycle_key': cycle}
    if status == 'sent':
        item['provider_message_id'] = msg or f'msg-{rcpt}'
    item.update(over)
    return {k: v for k, v in item.items() if v is not None}


def run(items, **kw):
    sel = nc.select_booking_claims(items, T, RID, kw.pop('window', START))
    return sel, nc.summarize(sel)


def test_the_b1_discrepancy_three_sent_claims_without_iso_timestamps_are_counted():
    items = [claim('c'), claim('s'), claim('a')]
    assert all('created_at' not in i and 'updated_at' not in i for i in items)   # the real claim shape
    sel, s = run(items)
    assert s['total'] == 3 and s['by_status'] == {'sent': 3} and s['distinct_recipients'] == 3
    ok, _ = nc.v12_check(s, expected_min=3)
    assert ok


def test_old_selector_reproduction_found_zero():
    ts = lambda x: max(str(x.get("created_at") or ""), str(x.get("updated_at") or ""))
    items = [claim('c'), claim('s'), claim('a')]
    old = [x for x in items if x.get("entity_type") == "NOTIFICATION_CLAIM" and x.get("request_id") == RID
           and ts(x)[:19] >= "2026-12-16T21:24:37"]
    assert old == []


def test_tenant_isolation_and_other_bookings():
    items = [claim('c'), claim('c', company=OTHER), claim('c', rid='req-synthetic-10'), claim('c', rid='req-synthetic')]
    sel, s = run(items)
    assert s['total'] == 1 and s['other_tenant_excluded'] == 1          # prefix-similar ids never match
    assert sel['claims'][0]['company_id'] == T


def test_distinct_recipients_and_cycles():
    items = [claim('c'), claim('s'), claim('c', cycle='cancellation:cyc-2'), claim('c', event='BOOKING_REQUESTED', cycle='booking:x')]
    _, s = run(items)
    assert s['total'] == 4 and s['distinct_recipients'] == 2
    assert s['recipients_per_cycle'] == {'BOOKING_REQUESTED|booking:x': 1, f'VISIT_CANCELLED|{CYCLE}': 2,
                                         'VISIT_CANCELLED|cancellation:cyc-2': 1}


def test_duplicate_records_are_ignored_once():
    c = claim('c')
    _, s = run([c, dict(c), claim('s')])
    assert s['total'] == 2 and s['duplicates_ignored'] == 1


def test_failed_pending_and_successful_claims():
    _, s = run([claim('c'), claim('s', status='released'), claim('a', status='pending')])
    assert s['by_status'] == {'pending': 1, 'released': 1, 'sent': 1}
    assert s['released_failed'] == 1 and s['pending'] == 1
    ok, detail = nc.v12_check(s)
    assert not ok and 'pending=1' in detail
    _, s2 = run([claim('c'), claim('s', status='released')])
    assert nc.v12_check(s2)[0]                                           # a released (failed) claim is retryable, not stuck


def test_missing_and_malformed_records_are_reported_not_counted():
    items = [
        claim('c'),
        claim('x', claimed_epoch=None),                                  # missing epoch
        claim('y', claimed_epoch='soon'),                                # unparseable epoch
        claim('z', company_id=OTHER),                                    # attribute disagrees with key
        {'PK': 'NOTIFCLAIM#broken', 'SK': 'RCPT#q', 'entity_type': 'NOTIFICATION_CLAIM'},
        {'PK': f'NOTIFCLAIM#{T}#{RID}#VISIT_CANCELLED#{CYCLE}', 'SK': 'X#1', 'entity_type': 'NOTIFICATION_CLAIM'},
        {'PK': f'NOTIFCLAIM#{T}#{RID}#VISIT_CANCELLED#{CYCLE}', 'SK': 'RCPT#w', 'entity_type': 'NOTIFICATION_LEDGER'},
        None, 'garbage', {'PK': 'REQ#x', 'SK': 'CLIENT#y'},
    ]
    sel, s = run(items)
    assert s['total'] == 1 and s['malformed'] == 6
    reasons = sorted(m['reason'] for m in sel['malformed'])
    assert reasons.count('MISSING_CLAIMED_EPOCH') == 2 and reasons.count('ATTRIBUTES_DISAGREE_WITH_KEY') == 1
    assert not nc.v12_check(s)[0]


def test_window_uses_claimed_epoch():
    _, s = run([claim('c', epoch=START - 1), claim('s', epoch=START)])
    assert s['total'] == 1 and s['outside_window'] == 1
    _, s_all = run([claim('c', epoch=START - 1)], window=None)
    assert s_all['total'] == 1


def test_shared_provider_message_ids_fail_v12():
    _, s = run([claim('c', msg='same'), claim('s', msg='same')])
    assert s['shared_message_ids'] == 1 and not nc.v12_check(s)[0]


def test_selector_matches_the_real_claim_writer_shape():
    from unittest.mock import MagicMock, patch
    from common.notifications import service as svc
    table = MagicMock()
    with patch('common.db.table', table):
        state, _ = svc._acquire_send_claim(T, RID, 'VISIT_CANCELLED', CYCLE, 'person@example.test')
    assert state == 'acquired'
    written = table.put_item.call_args.kwargs['Item']
    _, s = run([written], window=None)
    assert s['total'] == 1 and s['pending'] == 1 and s['malformed'] == 0
