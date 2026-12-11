-- Slow Postgres part 5: NULLS LAST on a NOT NULL column against an index built without it. Run after 01_setup.sql.
SET timezone = 'UTC';
SET max_parallel_workers_per_gather = 0;
\echo ### 1. ASC index read backwards gives DESC NULLS FIRST, the default for DESC
EXPLAIN (ANALYZE, BUFFERS) SELECT id, country, status, amount_cents, created_at FROM orders ORDER BY created_at DESC LIMIT 50;
\echo ### 2. NULLS LAST asks for an order the index does not have, even though created_at is NOT NULL
EXPLAIN (ANALYZE, BUFFERS) SELECT id, country, status, amount_cents, created_at FROM orders ORDER BY created_at DESC NULLS LAST LIMIT 50;
\echo ### 3. An index built with the same NULLS clause
BEGIN;
CREATE INDEX orders_created_desc_nl_idx ON orders (created_at DESC NULLS LAST, id DESC);
EXPLAIN (ANALYZE, BUFFERS) SELECT id, country, status, amount_cents, created_at FROM orders ORDER BY created_at DESC NULLS LAST LIMIT 50;
ROLLBACK;
