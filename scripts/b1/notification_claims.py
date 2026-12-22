"""B1 verifier: offline selection and summary of notification send claims (read-only, no AWS).

Correction of the B1 functional-acceptance verifier (q_verify V12). It selected claims with
``request_id == RID`` and an ISO ``created_at``/``updated_at`` inside the run window. Claim records
(common.notifications.service._acquire_send_claim) carry neither timestamp: they store an integer
``claimed_epoch``. Every claim therefore fell outside the window and V12 reported 0 claims while 3
valid ``sent`` claims existed.

A claim belongs to a booking when its key is ``NOTIFCLAIM#<company_id>#<request_id>#...`` and its
attributes agree with that key. The window uses ``claimed_epoch``. Records that look like claims but
cannot be attributed are reported as malformed, never silently dropped or counted.

Input is a list of already-read items (for example a scan result or a synthetic fixture).
"""
from collections import Counter

CLAIM_ENTITY = 'NOTIFICATION_CLAIM'
CLAIM_PK_PREFIX = 'NOTIFCLAIM#'
STATUSES = ('sent', 'pending', 'released')


def _claim_key_parts(pk):
    """('company', 'request', 'event', 'cycle') from a claim PK, or None."""
    if not isinstance(pk, str) or not pk.startswith(CLAIM_PK_PREFIX):
        return None
    parts = pk[len(CLAIM_PK_PREFIX):].split('#', 3)
    if len(parts) != 4 or not all(parts[:3]):
        return None
    return tuple(parts)


def _looks_like_claim(item):
    return isinstance(item, dict) and (
        item.get('entity_type') == CLAIM_ENTITY or str(item.get('PK') or '').startswith(CLAIM_PK_PREFIX))


def select_booking_claims(items, company_id, request_id, window_start_epoch=None):
    """Return the claims of one booking in one tenant, plus everything excluded and why."""
    selected, malformed, other_tenant, outside_window, duplicates = [], [], 0, 0, 0
    seen = set()
    for item in items or []:
        if not _looks_like_claim(item):
            continue
        pk, sk = item.get('PK'), item.get('SK')
        parts = _claim_key_parts(pk)
        if parts is None or not isinstance(sk, str) or not sk.startswith('RCPT#') or item.get('entity_type') != CLAIM_ENTITY:
            malformed.append({'reason': 'BAD_KEY_OR_TYPE', 'PK': str(pk)[:80]})
            continue
        k_company, k_request, k_event, k_cycle = parts
        if k_request != request_id:
            continue                                            # another booking
        if k_company != company_id:
            other_tenant += 1                                   # same booking id, other tenant: never counted
            continue
        if item.get('company_id') != k_company or item.get('request_id') != k_request \
                or item.get('event_type') != k_event or item.get('cycle_key') != k_cycle:
            malformed.append({'reason': 'ATTRIBUTES_DISAGREE_WITH_KEY', 'PK': pk[:80]})
            continue
        epoch = item.get('claimed_epoch')
        try:
            epoch = int(epoch)
        except (TypeError, ValueError):
            malformed.append({'reason': 'MISSING_CLAIMED_EPOCH', 'PK': pk[:80]})
            continue
        if window_start_epoch is not None and epoch < int(window_start_epoch):
            outside_window += 1
            continue
        if (pk, sk) in seen:
            duplicates += 1                                     # e.g. overlapping scan pages
            continue
        seen.add((pk, sk))
        selected.append(item)
    return {'claims': selected, 'malformed': malformed, 'other_tenant_excluded': other_tenant,
            'outside_window': outside_window, 'duplicates_ignored': duplicates}


def summarize(selection):
    """Counts for the verifier output. Recipients are identified only by their key digest."""
    claims = selection['claims']
    status = Counter(str(c.get('claim_status')) for c in claims)
    by_cycle = Counter((c.get('event_type'), c.get('cycle_key')) for c in claims)
    recipients_per_cycle = {f"{e}|{k}": n for (e, k), n in sorted(by_cycle.items())}
    unknown_status = sum(n for s, n in status.items() if s not in STATUSES)
    sent_without_id = sum(1 for c in claims if c.get('claim_status') == 'sent' and not c.get('provider_message_id'))
    message_ids = [c.get('provider_message_id') for c in claims if c.get('provider_message_id')]
    return {
        'total': len(claims),
        'by_status': dict(sorted(status.items())),
        'distinct_recipients': len({c.get('SK') for c in claims}),
        'recipients_per_cycle': recipients_per_cycle,
        'pending': status.get('pending', 0),
        'released_failed': status.get('released', 0),
        'unknown_status': unknown_status,
        'sent_without_message_id': sent_without_id,
        'shared_message_ids': len(message_ids) - len(set(message_ids)),
        'malformed': len(selection['malformed']),
        'other_tenant_excluded': selection['other_tenant_excluded'],
        'outside_window': selection['outside_window'],
        'duplicates_ignored': selection['duplicates_ignored'],
    }


def v12_check(summary, expected_min=0):
    """V12: no claim pending, nothing malformed or of unknown state, enough claims seen."""
    ok = (summary['pending'] == 0 and summary['malformed'] == 0 and summary['unknown_status'] == 0
          and summary['shared_message_ids'] == 0 and summary['total'] >= expected_min)
    return ok, (f"claims={summary['total']} by_status={summary['by_status']} pending={summary['pending']} "
                f"malformed={summary['malformed']} other_tenant_excluded={summary['other_tenant_excluded']}")
