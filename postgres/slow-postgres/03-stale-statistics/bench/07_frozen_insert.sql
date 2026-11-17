-- PostgreSQL 18 scales the insert vacuum threshold by the share of the table that isn't frozen yet.
-- Run on a fresh database right after 01_setup.sql: freeze the table, load the same 400,000 orders as
-- 04_bulk_load.sql, and wait for autovacuum. 18 vacuums the table, 17 doesn't, and neither analyzes it.
\timing on
SET max_parallel_workers_per_gather = 0;
SELECT setseed(0.44);
SELECT current_setting('server_version_num')::int >= 180000 AS pg18 \gset

\echo '### 1. VACUUM (FREEZE): every page all-frozen'
VACUUM (FREEZE) orders;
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
SELECT clock_timestamp() AS loaded_at, n_ins_since_vacuum, n_mod_since_analyze,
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
EXPLAIN SELECT * FROM orders WHERE created_at >= '2026-10-01';

\echo '### 3. wait up to 3 minutes for autovacuum'
DO $$
DECLARE v0 bigint; a0 bigint; t0 timestamptz := clock_timestamp();
BEGIN
  SELECT autovacuum_count, autoanalyze_count INTO v0, a0 FROM pg_stat_user_tables WHERE relname = 'orders';
  LOOP
    PERFORM pg_stat_clear_snapshot();
    EXIT WHEN (SELECT autovacuum_count > v0 OR autoanalyze_count > a0 FROM pg_stat_user_tables WHERE relname = 'orders')
           OR clock_timestamp() - t0 > interval '3 minutes';
    PERFORM pg_sleep(1);
  END LOOP;
END $$;
SELECT clock_timestamp() AS seen_at, last_autovacuum, autovacuum_count, last_autoanalyze, autoanalyze_count,
       n_ins_since_vacuum, n_mod_since_analyze
FROM pg_stat_user_tables WHERE relname = 'orders';
SELECT relpages, reltuples::bigint FROM pg_class WHERE relname = 'orders';
EXPLAIN SELECT * FROM orders;
EXPLAIN SELECT * FROM orders WHERE created_at >= '2026-10-01';
SELECT count(*) FILTER (WHERE created_at >= '2026-10-01') AS since_oct FROM orders;
