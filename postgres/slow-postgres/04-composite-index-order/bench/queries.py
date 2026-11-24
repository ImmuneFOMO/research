# The queries and index sets bench.py runs. Every query is an aggregate or LIMIT 50, so psql prints almost nothing.
WEEK = "created_at >= '2026-12-07' AND created_at < '2026-12-14'"
Q = {
    'eq_range':       f"SELECT count(*), sum(amount_cents) FROM orders WHERE status = 'failed' AND {WEEK}",
    'eq_range_count': f"SELECT count(*) FROM orders WHERE status = 'failed' AND {WEEK}",
    'eq_range_30d':   "SELECT count(*), sum(amount_cents) FROM orders WHERE status = 'failed' AND created_at >= '2026-11-14' AND created_at < '2026-12-14'",
    'eq_range_90d':   "SELECT count(*), sum(amount_cents) FROM orders WHERE status = 'failed' AND created_at >= '2026-09-15' AND created_at < '2026-12-14'",
    'eq':             "SELECT count(*), sum(amount_cents) FROM orders WHERE status = 'pending'",
    'range':          "SELECT count(*), sum(amount_cents) FROM orders WHERE created_at >= '2026-12-13' AND created_at < '2026-12-14'",
    'order':          "SELECT id, amount_cents, created_at FROM orders WHERE status = 'failed' ORDER BY created_at DESC LIMIT 50",
    'order_in':       "SELECT id, amount_cents, created_at FROM orders WHERE status IN ('failed', 'pending') ORDER BY created_at DESC LIMIT 50",
}
MIX = list(Q)
EQR = ['eq_range', 'eq_range_30d', 'eq_range_90d']
# name: (indexes kept visible, SET LOCAL settings, queries). Every other index on orders except the primary key
# is dropped inside a transaction that rolls back, so the planner sees only these.
CASES = {
    'status_created': (['orders_status_created_idx'], '', MIX),
    'created_status': (['orders_created_status_idx'], '', MIX),
    # the same index with Seq Scan switched off: what using it for a query on the second column alone costs
    # ((status, created_at) with only a created_at range is skip_4_forced below)
    'created_status_forced': (['orders_created_status_idx'], 'SET LOCAL enable_seqscan = off;', ['eq']),
    'two_single':     (['orders_status_idx', 'orders_created_idx'], '', MIX),
    'two_single_bitmap': (['orders_status_idx', 'orders_created_idx'], 'SET LOCAL enable_indexscan = off;', EQR),
    # skip scan: range-only query against (x, created_at) with more and more distinct x values,
    # once as the planner picks it and once with Seq Scan off to see the index path and its estimated cost
    'skip_4': (['orders_status_created_idx'], '', ['range']),
    'skip_4_forced': (['orders_status_created_idx'], 'SET LOCAL enable_seqscan = off;', ['range']),
    'skip_100': (['orders_c100_created_idx'], '', ['range']),
    'skip_100_forced': (['orders_c100_created_idx'], 'SET LOCAL enable_seqscan = off;', ['range']),
    'skip_1000': (['orders_c1000_created_idx'], '', ['range']),
    'skip_1000_forced': (['orders_c1000_created_idx'], 'SET LOCAL enable_seqscan = off;', ['range']),
    'skip_10000': (['orders_c10000_created_idx'], '', ['range']),
    'skip_10000_forced': (['orders_c10000_created_idx'], 'SET LOCAL enable_seqscan = off;', ['range']),
    'skip_20000': (['orders_c20000_created_idx'], '', ['range']),
    'skip_20000_forced': (['orders_c20000_created_idx'], 'SET LOCAL enable_seqscan = off;', ['range']),
    'skip_50000': (['orders_c50000_created_idx'], '', ['range']),
    'skip_50000_forced': (['orders_c50000_created_idx'], 'SET LOCAL enable_seqscan = off;', ['range']),
    'skip_100000': (['orders_c100000_created_idx'], '', ['range']),
    'skip_100000_forced': (['orders_c100000_created_idx'], 'SET LOCAL enable_seqscan = off;', ['range']),
    'skip_200000': (['orders_customer_created_idx'], '', ['range']),
    'skip_200000_forced': (['orders_customer_created_idx'], 'SET LOCAL enable_seqscan = off;', ['range']),
}
