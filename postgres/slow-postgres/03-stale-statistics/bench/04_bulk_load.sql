-- A bulk load of new rows, under the analyze threshold: what the planner notices without ANALYZE.
-- Run after 03_timeline.py.
\timing on
SET max_parallel_workers_per_gather = 0;
SELECT setseed(0.44);
-- PostgreSQL 18 has pg_class.relallfrozen and scales the insert vacuum threshold by the unfrozen share of the table
SELECT current_setting('server_version_num')::int >= 180000 AS pg18 \gset

\echo '### 1. before the load'
SELECT relpages, reltuples::bigint FROM pg_class WHERE relname = 'orders';
SELECT count(*), max(created_at) FROM orders;
EXPLAIN SELECT * FROM orders;
EXPLAIN SELECT * FROM orders WHERE created_at >= '2026-10-01';

\echo '### 2. load October and November 2026: 400,000 orders in one INSERT'
INSERT INTO orders
SELECT 5000000 + s.g, s.cust,
       CASE WHEN s.r < 0.50 THEN 'delivered' WHEN s.r < 0.80 THEN 'shipped' WHEN s.r < 0.96 THEN 'paid'
            WHEN s.r < 0.99 THEN 'cancelled' ELSE 'refunded' END,
       (random() * 20000)::int,
       timestamptz '2026-10-01 00:00:00+00' + s.g * interval '8 seconds',
       c.country, c.city, lpad(s.slot::text, 5, '0')
FROM (SELECT g, 1 + (g * 7919) % 1000000 AS cust, ((1 + (g * 7919) % 1000000) * 761) % 20000 AS slot, random() AS r
      FROM generate_series(1::bigint, 400000) AS g) AS s
JOIN cities AS c ON s.slot >= c.lo AND s.slot < c.hi;
SELECT pg_sleep(1);
SELECT n_mod_since_analyze, n_ins_since_vacuum, last_autoanalyze, autoanalyze_count,
       (current_setting('autovacuum_analyze_threshold')::float
        + current_setting('autovacuum_analyze_scale_factor')::float * c.reltuples)::bigint AS analyze_threshold
FROM pg_stat_user_tables s JOIN pg_class c ON c.oid = s.relid WHERE s.relname = 'orders';
\if :pg18
SELECT c.relpages, c.relallvisible, c.relallfrozen, c.reltuples::bigint, s.n_ins_since_vacuum,
       (current_setting('autovacuum_vacuum_insert_threshold')::float
        + current_setting('autovacuum_vacuum_insert_scale_factor')::float * c.reltuples
          * (1 - least(c.relallfrozen, c.relpages)::float / greatest(c.relpages, 1)))::bigint AS insert_threshold
FROM pg_stat_user_tables s JOIN pg_class c ON c.oid = s.relid WHERE s.relname = 'orders';
\else
SELECT c.relpages, c.relallvisible, c.reltuples::bigint, s.n_ins_since_vacuum,
       (current_setting('autovacuum_vacuum_insert_threshold')::float
        + current_setting('autovacuum_vacuum_insert_scale_factor')::float * c.reltuples)::bigint AS insert_threshold
FROM pg_stat_user_tables s JOIN pg_class c ON c.oid = s.relid WHERE s.relname = 'orders';
\endif

\echo '### 3. the table size: pg_class is stale, the estimate is not'
SELECT relpages, reltuples::bigint, pg_relation_size('orders') / 8192 AS pages_now FROM pg_class WHERE relname = 'orders';
SELECT last_autovacuum, autovacuum_count FROM pg_stat_user_tables WHERE relname = 'orders';
EXPLAIN SELECT * FROM orders;
SELECT count(*) FROM orders;

\echo '### 4. new values past the end of the histogram, no index on created_at'
EXPLAIN SELECT * FROM orders WHERE created_at >= '2026-10-01';
EXPLAIN SELECT * FROM orders WHERE created_at >= '2026-11-01';
SELECT count(*) FILTER (WHERE created_at >= '2026-10-01') AS since_oct, count(*) FILTER (WHERE created_at >= '2026-11-01') AS since_nov
FROM orders;

\echo '### 5. the same with an index on created_at: the planner reads the real maximum from it'
CREATE INDEX orders_created_at_idx ON orders (created_at);
EXPLAIN SELECT * FROM orders WHERE created_at >= '2026-10-01';
EXPLAIN SELECT * FROM orders WHERE created_at >= '2026-11-01';

\echo '### 6. after ANALYZE'
ANALYZE VERBOSE orders;
EXPLAIN SELECT * FROM orders WHERE created_at >= '2026-10-01';
EXPLAIN SELECT * FROM orders WHERE created_at >= '2026-11-01';
DROP INDEX orders_created_at_idx;

\echo '### 7. a temp table: autovacuum never analyzes it, so the planner uses default selectivities'
CREATE TEMP TABLE recent AS SELECT * FROM orders WHERE created_at >= '2026-10-01';
EXPLAIN SELECT * FROM recent;
EXPLAIN SELECT * FROM recent WHERE status = 'shipped';
EXPLAIN SELECT * FROM recent WHERE amount_cents < 1000;
SELECT count(*) AS rows, count(*) FILTER (WHERE status = 'shipped') AS shipped, count(*) FILTER (WHERE amount_cents < 1000) AS under_1000
FROM recent;
ANALYZE recent;
EXPLAIN SELECT * FROM recent WHERE status = 'shipped';
EXPLAIN SELECT * FROM recent WHERE amount_cents < 1000;
DROP TABLE recent;

\echo '### 8. the 400,000 inserts against the insert vacuum threshold: wait up to 2 minutes for an autovacuum VACUUM'
\if :pg18
SELECT c.relpages, c.relallvisible, c.relallfrozen, c.reltuples::bigint, s.n_ins_since_vacuum,
       (current_setting('autovacuum_vacuum_insert_threshold')::float
        + current_setting('autovacuum_vacuum_insert_scale_factor')::float * c.reltuples
          * (1 - least(c.relallfrozen, c.relpages)::float / greatest(c.relpages, 1)))::bigint AS insert_threshold
FROM pg_stat_user_tables s JOIN pg_class c ON c.oid = s.relid WHERE s.relname = 'orders';
\else
SELECT c.relpages, c.relallvisible, c.reltuples::bigint, s.n_ins_since_vacuum,
       (current_setting('autovacuum_vacuum_insert_threshold')::float
        + current_setting('autovacuum_vacuum_insert_scale_factor')::float * c.reltuples)::bigint AS insert_threshold
FROM pg_stat_user_tables s JOIN pg_class c ON c.oid = s.relid WHERE s.relname = 'orders';
\endif
SELECT clock_timestamp() AS waiting_since, autovacuum_count FROM pg_stat_user_tables WHERE relname = 'orders';
DO $$
DECLARE c0 bigint; t0 timestamptz := clock_timestamp();
BEGIN
  SELECT autovacuum_count INTO c0 FROM pg_stat_user_tables WHERE relname = 'orders';
  LOOP
    PERFORM pg_stat_clear_snapshot();
    EXIT WHEN (SELECT autovacuum_count FROM pg_stat_user_tables WHERE relname = 'orders') > c0
           OR clock_timestamp() - t0 > interval '2 minutes';
    PERFORM pg_sleep(1);
  END LOOP;
END $$;
SELECT clock_timestamp() AS seen_at, last_autovacuum, autovacuum_count, last_autoanalyze, autoanalyze_count,
       n_ins_since_vacuum, n_mod_since_analyze
FROM pg_stat_user_tables WHERE relname = 'orders';
SELECT relpages, reltuples::bigint FROM pg_class WHERE relname = 'orders';
EXPLAIN SELECT * FROM orders;
