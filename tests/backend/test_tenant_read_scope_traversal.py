"""Regression tests for read_confidential_page traversal (P0 admin request list, 2026-12-14).
Pure in-memory scan simulator; no AWS, no network. Destination in repo: tests/backend/test_tenant_read_scope_traversal.py"""
import os, sys, unittest
from common import tenant_read_scope as trs
from common.tenant_read_scope import read_confidential_page, PaginationTraversalLimitReached

KEYS = ("PK", "SK")


class FakeTable:
    """Scan semantics: evaluate up to Limit rows after ExclusiveStartKey, return matches,
    LastEvaluatedKey = last evaluated row if more rows remain."""
    def __init__(self, rows, match):
        self.rows, self.match, self.calls = rows, match, []

    def scan(self, Limit, FilterExpression=None, ExclusiveStartKey=None, **_):
        self.calls.append(Limit)
        start = 0
        if ExclusiveStartKey:
            idx = next(i for i, r in enumerate(self.rows) if r["PK"] == ExclusiveStartKey["PK"] and r["SK"] == ExclusiveStartKey["SK"])
            start = idx + 1
        chunk = self.rows[start:start + Limit]
        out = {"Items": [r for r in chunk if self.match(r)]}
        if start + Limit < len(self.rows):
            last = chunk[-1]
            out["LastEvaluatedKey"] = {"PK": last["PK"], "SK": last["SK"]}
        return out


def table(n_total, req_positions, tenant_of=lambda i: "tog_and_dogs"):
    rows = []
    for i in range(n_total):
        if i in req_positions:
            rows.append({"PK": f"REQ#{i:05d}", "SK": f"CLIENT#c{i}", "company_id": tenant_of(i), "status": "PENDING_REVIEW", "secret_note": f"n{i}"})
        else:
            rows.append({"PK": f"NOTIF#{i:05d}", "SK": f"REQUEST#{i}", "company_id": "tog_and_dogs"})
    return FakeTable(rows, admin_match())


def admin_match(tenant="tog_and_dogs"):
    return lambda r: r["PK"].startswith("REQ#") and r.get("company_id", tenant) == tenant and r.get("status") not in ("DELETED", "ARCHIVED")


def drain(t, limit=1000):
    """Follow cursors like a paginating client; return all rows and number of API pages."""
    rows, key, pages = [], None, 0
    while True:
        kw = {"Limit": limit, "FilterExpression": None}
        if key: kw["ExclusiveStartKey"] = key
        res = read_confidential_page(t.scan, kw, key_fields=KEYS)
        pages += 1
        rows += res["Items"]
        key = res.get("LastEvaluatedKey")
        if key:
            last = res["Items"][-1]
            assert key == {"PK": last["PK"], "SK": last["SK"]}, "cursor must be a returned row"
        if not key:
            return rows, pages
        assert pages < 100


class Traversal(unittest.TestCase):
    def test_production_shape_1019_items_12_sparse_requests(self):
        # Reproduces the incident: 1019 items, 12 matching requests, trailing non-matching rows.
        reqs = {3, 50, 120, 300, 301, 480, 600, 777, 880, 950, 990, 998}
        t = table(1019, reqs)
        res = read_confidential_page(t.scan, {"Limit": 1000}, key_fields=KEYS)
        self.assertEqual(sorted(r["PK"] for r in res["Items"]), sorted(f"REQ#{i:05d}" for i in reqs))
        self.assertNotIn("LastEvaluatedKey", res)
        self.assertEqual(t.calls, [1000, 1000], "every read keeps the full evaluation limit")

    def test_cap_with_rows_returns_rows_and_row_cursor(self):
        # Sparse rows early, then >15 evaluation pages of non-matching rows.
        t = table(20000, {1, 2})
        res = read_confidential_page(t.scan, {"Limit": 1000}, key_fields=KEYS)
        self.assertEqual([r["PK"] for r in res["Items"]], ["REQ#00001", "REQ#00002"])
        self.assertEqual(res["LastEvaluatedKey"], {"PK": "REQ#00002", "SK": "CLIENT#c2"})
        self.assertEqual(len(t.calls), trs.MAX_TENANT_PAGE_READS)

    def test_old_algorithm_failed_on_this_shape(self):
        # Documents the defect: the shipped helper raised on the same data.
        reqs = {3, 50, 120, 300, 301, 480, 600, 777, 880, 950, 990, 998}
        t = table(1019, reqs)
        old = _old_read_confidential_page
        with self.assertRaises(PaginationTraversalLimitReached):
            old(t.scan, {"Limit": 1000}, key_fields=KEYS)

    def test_large_sparse_table_many_pages_no_loss_no_duplicates(self):
        reqs = set(range(7, 30000, 97))
        t = table(30000, reqs)
        rows, pages = drain(t)
        pks = [r["PK"] for r in rows]
        self.assertEqual(len(pks), len(set(pks)), "no duplicates")
        self.assertEqual(set(pks), {f"REQ#{i:05d}" for i in reqs}, "no lost rows")
        self.assertGreater(pages, 1, "multiple API pages")

    def test_dense_matches_truncated_to_limit_and_resumed(self):
        reqs = set(range(0, 2500))
        t = table(2500, reqs)
        res = read_confidential_page(t.scan, {"Limit": 1000}, key_fields=KEYS)
        self.assertEqual(len(res["Items"]), 1000)
        rows, _ = drain(t)
        self.assertEqual(len(rows), 2500)
        self.assertEqual(len({r["PK"] for r in rows}), 2500)

    def test_small_limit_overflow_within_one_read(self):
        reqs = set(range(0, 50, 2))
        t = table(50, reqs)
        rows, pages = drain(t, limit=7)
        self.assertEqual({r["PK"] for r in rows}, {f"REQ#{i:05d}" for i in reqs})
        self.assertEqual(len(rows), len(reqs))

    def test_exact_limit_at_exhaustion_has_no_cursor(self):
        t = table(10, set(range(10)))
        res = read_confidential_page(t.scan, {"Limit": 10}, key_fields=KEYS)
        self.assertEqual(len(res["Items"]), 10)
        self.assertNotIn("LastEvaluatedKey", res)

    def test_cursor_is_always_a_returned_row(self):
        # 17,000 rows: the first call hits the 16-read cap after 16,000 rows and must return
        # its rows with a cursor at the last returned row; the second call finishes the scan.
        reqs = {5, 2600}
        t = table(17000, reqs)
        res = read_confidential_page(t.scan, {"Limit": 1000}, key_fields=KEYS)
        self.assertEqual([r["PK"] for r in res["Items"]], ["REQ#00005", "REQ#02600"])
        self.assertEqual(res["LastEvaluatedKey"], {"PK": "REQ#02600", "SK": "CLIENT#c2600"})
        rows, _ = drain(t)
        self.assertEqual({r["PK"] for r in rows}, {"REQ#00005", "REQ#02600"})

    def test_cap_with_zero_rows_still_fails_generically(self):
        t = table(20000, set())
        with self.assertRaises(PaginationTraversalLimitReached):
            read_confidential_page(t.scan, {"Limit": 1000}, key_fields=KEYS)
        self.assertEqual(len(t.calls), trs.MAX_TENANT_PAGE_READS)

    def test_read_cap_bounds_reads(self):
        t = table(200000, {150000})
        try:
            read_confidential_page(t.scan, {"Limit": 1000}, key_fields=KEYS)
        except PaginationTraversalLimitReached:
            pass
        self.assertLessEqual(len(t.calls), trs.MAX_TENANT_PAGE_READS)

    def test_tenant_isolation_foreign_rows_never_returned_or_used_as_cursor(self):
        reqs = set(range(0, 3000, 3))
        t = table(3000, reqs, tenant_of=lambda i: "test_tenant_alpha" if i % 2 else "tog_and_dogs")
        rows, _ = drain(t)
        self.assertTrue(rows)
        self.assertTrue(all(r["company_id"] == "tog_and_dogs" for r in rows))
        expected = {f"REQ#{i:05d}" for i in reqs if i % 2 == 0}
        self.assertEqual({r["PK"] for r in rows}, expected)

    def test_alpha_tenant_sees_only_alpha(self):
        reqs = set(range(0, 3000, 3))
        t = table(3000, reqs, tenant_of=lambda i: "test_tenant_alpha" if i % 2 else "tog_and_dogs")
        t.match = admin_match("test_tenant_alpha")
        rows, _ = drain(t)
        self.assertTrue(all(r["company_id"] == "test_tenant_alpha" for r in rows))

    def test_repeated_evaluated_key_fails(self):
        def stuck(**kw):
            return {"Items": [], "LastEvaluatedKey": {"PK": "X", "SK": "Y"}}
        with self.assertRaises(PaginationTraversalLimitReached):
            read_confidential_page(stuck, {"Limit": 1000}, key_fields=KEYS)

    def test_malformed_evaluated_key_fails(self):
        def bad(**kw):
            return {"Items": [], "LastEvaluatedKey": {"PK": "X"}}
        with self.assertRaises(PaginationTraversalLimitReached):
            read_confidential_page(bad, {"Limit": 1000}, key_fields=KEYS)

    def test_rows_returned_unmodified(self):
        t = table(1500, {10, 1400})
        res = read_confidential_page(t.scan, {"Limit": 1000}, key_fields=KEYS)
        self.assertEqual(res["Items"][0], t.rows[10])


def _old_read_confidential_page(read_page, read_kwargs, *, key_fields):
    """Verbatim copy of the shipped (origin/main 9315fd1) algorithm, for the defect test."""
    kwargs = dict(read_kwargs)
    page_limit = kwargs['Limit']
    items = []
    seen_keys = []
    if kwargs.get('ExclusiveStartKey'):
        seen_keys.append(kwargs['ExclusiveStartKey'])
    for _ in range(16):
        response = read_page(**kwargs)
        page_items = response.get('Items', [])
        items.extend(page_items)
        if len(items) > page_limit:
            raise PaginationTraversalLimitReached()
        evaluated_key = response.get('LastEvaluatedKey')
        if not evaluated_key:
            return {'Items': items}
        if (not isinstance(evaluated_key, dict) or set(evaluated_key) != set(key_fields) or evaluated_key in seen_keys):
            raise PaginationTraversalLimitReached()
        seen_keys.append(evaluated_key)
        if page_items:
            last_item = page_items[-1]
            if all(field in last_item for field in key_fields) and all(last_item[field] == evaluated_key[field] for field in key_fields):
                return {'Items': items, 'LastEvaluatedKey': {field: last_item[field] for field in key_fields}}
        kwargs['ExclusiveStartKey'] = evaluated_key
        if items:
            kwargs['Limit'] = 1
    raise PaginationTraversalLimitReached()


