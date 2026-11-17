-- Where the planner's row estimates come from, right after 01_setup.sql.
\timing on

\echo '### 1. what ANALYZE stored: table size and per-column statistics'
SELECT relpages, reltuples::bigint FROM pg_class WHERE relname = 'orders';
SELECT attname, null_frac, n_distinct, correlation,
       array_length(most_common_vals::text::text[], 1) AS mcv_entries,
       array_length(histogram_bounds::text::text[], 1) AS histogram_bounds
FROM pg_stats WHERE tablename = 'orders' ORDER BY attname;
SELECT most_common_vals, most_common_freqs FROM pg_stats WHERE tablename = 'orders' AND attname = 'status';

\echo '### 2. a value in the MCV list: reltuples x its frequency'
EXPLAIN SELECT * FROM orders WHERE status = 'paid';
SELECT round(c.reltuples * s.most_common_freqs[array_position(s.most_common_vals::text::text[], 'paid')]) AS estimate
FROM pg_class c, pg_stats s WHERE c.relname = 'orders' AND s.tablename = 'orders' AND s.attname = 'status';
SELECT count(*) AS actual FROM orders WHERE status = 'paid';

\echo '### 3. no MCV list: reltuples / n_distinct'
EXPLAIN SELECT * FROM orders WHERE customer_id = 648065;
SELECT round(c.reltuples / (-s.n_distinct * c.reltuples)) AS estimate
FROM pg_class c, pg_stats s WHERE c.relname = 'orders' AND s.tablename = 'orders' AND s.attname = 'customer_id';

\echo '### 4. a range: the histogram, 100 buckets with the same number of rows in each'
SELECT (histogram_bounds::text::text[])[1] AS first_bound, (histogram_bounds::text::text[])[101] AS last_bound
FROM pg_stats WHERE tablename = 'orders' AND attname = 'created_at';
EXPLAIN SELECT * FROM orders WHERE created_at >= '2025-06-01' AND created_at < '2025-06-08';
SELECT count(*) AS actual FROM orders WHERE created_at >= '2025-06-01' AND created_at < '2025-06-08';

\echo '### 5. a value ANALYZE never saw: the MCV list already covers every row'
SELECT sum(f) AS mcv_total FROM pg_stats, unnest(most_common_freqs) AS f WHERE tablename = 'orders' AND attname = 'status';
EXPLAIN SELECT * FROM orders WHERE status = 'archived';

\echo '### 6. the endpoint before the backfill'
EXPLAIN (ANALYZE, BUFFERS) SELECT id, status, amount_cents, created_at FROM orders WHERE customer_id = 648065 AND status = 'archived';

\echo '### 7. default_statistics_target: sample size and ANALYZE time'
SET default_statistics_target = 1000;
ANALYZE VERBOSE orders;
SELECT attname, n_distinct, array_length(histogram_bounds::text::text[], 1) AS histogram_bounds
FROM pg_stats WHERE tablename = 'orders' AND attname IN ('customer_id', 'postcode', 'created_at') ORDER BY attname;
SET default_statistics_target = 10000;
ANALYZE VERBOSE orders;
SELECT attname, n_distinct, array_length(histogram_bounds::text::text[], 1) AS histogram_bounds
FROM pg_stats WHERE tablename = 'orders' AND attname IN ('customer_id', 'postcode', 'created_at') ORDER BY attname;
RESET default_statistics_target;
ANALYZE VERBOSE orders;
SELECT attname, n_distinct, array_length(histogram_bounds::text::text[], 1) AS histogram_bounds
FROM pg_stats WHERE tablename = 'orders' AND attname IN ('customer_id', 'postcode', 'created_at') ORDER BY attname;
SELECT n_mod_since_analyze, last_analyze, last_autoanalyze, autoanalyze_count FROM pg_stat_user_tables WHERE relname = 'orders';
