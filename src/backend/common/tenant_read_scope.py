"""Tenant read filters and bounded, response-confidential pagination."""
from boto3.dynamodb.conditions import Attr
# Historical untagged records belong only to this tenant, not an environment default.
LEGACY_PRIMARY_COMPANY_ID = "tog_and_dogs"
# Bound read amplification independently of caller-supplied pagination parameters.
MAX_TENANT_PAGE_READS = 16
class PaginationTraversalLimitReached(Exception):
    """A confidential continuation boundary could not be established safely."""
    def __init__(self):
        super().__init__("PAGINATION_TRAVERSAL_LIMIT_REACHED")
def build_tenant_read_filter(company_id, *, allow_primary_legacy=False):
    """Match exact tenant tags, optionally including the primary's absent tags.
    NULL, empty and malformed stored tags are not absent attributes. Invalid
    resolved tenant IDs match nothing; this helper does not resolve identity or
    grant access based on roles.
    """
    company = Attr("company_id")
    if not isinstance(company_id, str) or not company_id or company_id.strip() != company_id:
        return company.exists() & company.not_exists()
    condition = company.eq(company_id)
    if allow_primary_legacy and company_id == LEGACY_PRIMARY_COMPANY_ID:
        condition = condition | company.not_exists()
    return condition
_ABSENT = object()


def effective_record_company(record):
    """In-memory twin of build_tenant_read_filter(..., allow_primary_legacy=True) for one
    record: an exact non-empty string tag is the owner; an ABSENT tag means the primary
    tenant; NULL, empty or malformed tags have no verifiable owner (None)."""
    if not isinstance(record, dict):
        return None
    tag = record.get("company_id", _ABSENT)
    if tag is _ABSENT:
        return LEGACY_PRIMARY_COMPANY_ID
    if isinstance(tag, str) and tag and tag.strip() == tag:
        return tag
    return None


def record_belongs_to_company(record, company_id):
    """True only when the record's verifiable owner equals ``company_id``."""
    owner = effective_record_company(record)
    return owner is not None and isinstance(company_id, str) and owner == company_id


def read_confidential_page(read_page, read_kwargs, *, key_fields):
    """Read until exhaustion, a safe boundary, a full result page or the read cap.
    The supplied database filter must enforce the complete tenant/role/read
    scope. LastEvaluatedKey describes an evaluated row, not necessarily a row
    passing that filter, so it is never published unless it equals the last
    returned row. Every public cursor is built from the last RETURNED
    (authorized) row. Resuming from that row's key is lossless: every row between
    it and the internal LastEvaluatedKey was evaluated and filtered out (or is
    re-read later), so no authorized row is skipped or duplicated.
    Every read keeps the original evaluation Limit (the former one-row boundary
    search could not reach the end of tables just over one evaluation page and
    failed closed with zero rows). At most `Limit` rows are returned; any extra
    rows from the last read are dropped and re-read on the next page. If the read
    cap is reached after collecting rows, those rows are returned with a cursor at
    the last returned row. Only a cap with zero collected rows, or an invalid,
    repeated or incomplete key, fails with the generic error.
    """
    kwargs = dict(read_kwargs)
    page_limit = kwargs['Limit']
    items = []
    seen_keys = []
    if kwargs.get('ExclusiveStartKey'):
        seen_keys.append(kwargs['ExclusiveStartKey'])

    def with_row_cursor(rows):
        last = rows[-1]
        if not all(field in last for field in key_fields):
            raise PaginationTraversalLimitReached()
        return {'Items': rows, 'LastEvaluatedKey': {field: last[field] for field in key_fields}}

    for _ in range(MAX_TENANT_PAGE_READS):
        response = read_page(**kwargs)
        page_items = response.get('Items', [])
        items.extend(page_items)
        evaluated_key = response.get('LastEvaluatedKey')
        if not evaluated_key:
            if len(items) > page_limit:
                return with_row_cursor(items[:page_limit])
            return {'Items': items}
        if (not isinstance(evaluated_key, dict)
                or set(evaluated_key) != set(key_fields)
                or evaluated_key in seen_keys):
            raise PaginationTraversalLimitReached()
        seen_keys.append(evaluated_key)
        if len(items) >= page_limit:
            return with_row_cursor(items[:page_limit])
        if page_items:
            last_item = page_items[-1]
            if (all(field in last_item for field in key_fields)
                    and all(last_item[field] == evaluated_key[field] for field in key_fields)):
                return {'Items': items,
                        'LastEvaluatedKey': {field: last_item[field] for field in key_fields}}
        # This continuation state is internal only and retains the same filter and Limit.
        kwargs['ExclusiveStartKey'] = evaluated_key
    if items:
        return with_row_cursor(items)
    raise PaginationTraversalLimitReached()
