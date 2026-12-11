# The queries and index sets bench.py runs. Every query returns at most 50 rows, so psql prints almost nothing.
COUNTRIES = ['US', 'GB', 'DE', 'FR', 'ES', 'NL', 'PL', 'PT', 'IE', 'AT', 'BE', 'NO', 'IS', 'LU']
PAGES = [1, 10, 100, 1000, 10000, 50000, 100000]
FEED = "SELECT id, country, status, amount_cents, created_at FROM orders"

Q = {
    'latest': f"{FEED} ORDER BY created_at DESC LIMIT 50",
    'latest_nulls_last': f"{FEED} ORDER BY created_at DESC NULLS LAST LIMIT 50",
    # the shipping queue: oldest paid orders first, and the same filter newest first
    'queue_oldest': "SELECT id, country, amount_cents, created_at FROM orders WHERE status = 'paid' ORDER BY created_at LIMIT 50",
    'queue_newest': "SELECT id, country, amount_cents, created_at FROM orders WHERE status = 'paid' ORDER BY created_at DESC LIMIT 50",
    **{f'country_{c}': f"SELECT id, status, amount_cents, created_at FROM orders WHERE country = '{c}' ORDER BY created_at DESC LIMIT 50" for c in COUNTRIES},
    **{f'offset_{p}': f"{FEED} ORDER BY created_at DESC, id DESC LIMIT 50 OFFSET {(p - 1) * 50}" for p in PAGES},
    # the inner query reads only the index, then 50 rows are fetched by primary key
    **{f'deferred_{p}': f"""SELECT o.id, o.country, o.status, o.amount_cents, o.created_at
FROM (SELECT id, created_at FROM orders ORDER BY created_at DESC, id DESC LIMIT 50 OFFSET {(p - 1) * 50}) p
JOIN orders o ON o.id = p.id ORDER BY p.created_at DESC, p.id DESC""" for p in PAGES},
    # keyset and the OR spelling of the same condition; {ts} and {id} are the last row of the previous page, filled in by bench.py
    **{f'keyset_{p}': f"{FEED} WHERE (created_at, id) < ('{{ts}}', {{id}}) ORDER BY created_at DESC, id DESC LIMIT 50" for p in PAGES},
    **{f'keyset_or_{p}': f"{FEED} WHERE created_at < '{{ts}}' OR (created_at = '{{ts}}' AND id < {{id}}) ORDER BY created_at DESC, id DESC LIMIT 50" for p in PAGES},
}

SORT, COUNTRY, STATUS, PARTIAL = 'orders_created_id_idx', 'orders_country_idx', 'orders_status_idx', 'orders_paid_created_idx'
CQ = [f'country_{c}' for c in COUNTRIES]
QUEUE = ['queue_oldest', 'queue_newest']
PQ = lambda kind: [f'{kind}_{p}' for p in PAGES]
# name: (indexes kept visible, SET LOCAL settings, queries). Every other index on orders except the primary key
# is dropped inside a transaction that rolls back, so the planner sees only these.
CASES = {
    'no_index':   ([], '', ['latest']),
    'sort_only':  ([SORT], '', ['latest', 'latest_nulls_last', *QUEUE, *CQ]),
    'filter_only': ([COUNTRY, STATUS], '', [*QUEUE, *CQ]),
    'both':       ([SORT, COUNTRY, STATUS], '', [*QUEUE, *CQ]),
    'partial':    ([SORT, COUNTRY, STATUS, PARTIAL], '', QUEUE),
    'pages':      ([SORT], '', [*PQ('offset'), *PQ('deferred'), *PQ('keyset'), *PQ('keyset_or')]),
}
