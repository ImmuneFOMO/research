-- What the two composite indexes hold, in their own order, where the query "failed orders this week" starts reading.
SET timezone = 'UTC';
SET max_parallel_workers_per_gather = 0;
-- (status, created_at): the failed orders of the week sit next to each other
SELECT status, created_at FROM orders
WHERE (status, created_at) >= ('failed', '2026-12-06 23:58')
ORDER BY status, created_at LIMIT 6;
-- (created_at, status): the week is one slice, with every status mixed in
SELECT created_at, status FROM orders
WHERE created_at >= '2026-12-06 23:59:54'
ORDER BY created_at, status LIMIT 24;
-- how many index entries each order walks past for the 4,031 failed orders of the week
SELECT count(*) FILTER (WHERE status = 'failed') AS failed_in_week, count(*) AS all_in_week
FROM orders WHERE created_at >= '2026-12-07' AND created_at < '2026-12-14';
-- plain EXPLAIN ANALYZE, no options: PostgreSQL 18 prints Buffers and Index Searches on its own, 17 prints neither
EXPLAIN (ANALYZE, COSTS OFF, TIMING OFF) SELECT count(*) FROM orders WHERE status = 'failed' AND created_at >= '2026-12-07' AND created_at < '2026-12-14';
