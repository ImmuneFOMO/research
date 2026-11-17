-- The same kind of change with the analyze threshold lowered for this one table. Run after 05_extended.sql.
\timing on

\echo '### 1. analyze threshold at 1% of the table instead of 10%'
ALTER TABLE orders SET (autovacuum_analyze_scale_factor = 0.01);
SELECT c.reltuples::bigint, (current_setting('autovacuum_analyze_threshold')::float + 0.01 * c.reltuples)::bigint AS analyze_threshold,
       s.n_mod_since_analyze, s.autoanalyze_count
FROM pg_stat_user_tables s JOIN pg_class c ON c.oid = s.relid WHERE s.relname = 'orders';
EXPLAIN SELECT * FROM orders WHERE status = 'on_hold';

\echo '### 2. 60,000 paid orders go on hold'
UPDATE orders SET status = 'on_hold' WHERE id IN (SELECT id FROM orders WHERE status = 'paid' ORDER BY id LIMIT 60000);
SELECT pg_sleep(1.1);
SELECT clock_timestamp() AS updated_at, n_mod_since_analyze, autoanalyze_count FROM pg_stat_user_tables WHERE relname = 'orders';

\echo '### 3. wait for autovacuum, at most 3 minutes'
DO $$
DECLARE c0 bigint; t0 timestamptz := clock_timestamp();
BEGIN
  SELECT autoanalyze_count INTO c0 FROM pg_stat_user_tables WHERE relname = 'orders';
  LOOP
    PERFORM pg_stat_clear_snapshot();
    EXIT WHEN (SELECT autoanalyze_count FROM pg_stat_user_tables WHERE relname = 'orders') > c0
           OR clock_timestamp() - t0 > interval '3 minutes';
    PERFORM pg_sleep(1);
  END LOOP;
END $$;
SELECT clock_timestamp() AS seen_at, last_autoanalyze, autoanalyze_count, n_mod_since_analyze FROM pg_stat_user_tables WHERE relname = 'orders';
EXPLAIN SELECT * FROM orders WHERE status = 'on_hold';
ALTER TABLE orders RESET (autovacuum_analyze_scale_factor);
