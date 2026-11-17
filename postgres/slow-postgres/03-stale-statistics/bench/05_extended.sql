-- Correlated columns: fresh statistics, wrong estimates, and what each kind of CREATE STATISTICS fixes.
-- Run after 04_bulk_load.sql (the table is freshly analyzed at that point).
\timing on

\echo '### 1. the real numbers'
SELECT count(*) FILTER (WHERE country = 'PT' AND city = 'Lisbon') AS pt_lisbon,
       count(*) FILTER (WHERE country = 'ES' AND city = 'Lisbon') AS es_lisbon,
       count(*) AS total
FROM orders;
SELECT count(*) AS city_postcode_groups FROM (SELECT DISTINCT city, postcode FROM orders) AS g;
SELECT attname, n_distinct, most_common_freqs[array_position(most_common_vals::text::text[], 'PT')] AS pt,
       most_common_freqs[array_position(most_common_vals::text::text[], 'ES')] AS es,
       most_common_freqs[array_position(most_common_vals::text::text[], 'Lisbon')] AS lisbon
FROM pg_stats WHERE tablename = 'orders' AND attname IN ('country', 'city', 'postcode') ORDER BY attname;

\echo '### 2. no extended statistics: the planner multiplies'
EXPLAIN SELECT * FROM orders WHERE country = 'PT' AND city = 'Lisbon';
EXPLAIN SELECT * FROM orders WHERE country = 'ES' AND city = 'Lisbon';
EXPLAIN SELECT city, postcode, count(*) FROM orders GROUP BY city, postcode;

\echo '### 3. dependencies: nothing changes until the next ANALYZE'
CREATE STATISTICS orders_dep (dependencies) ON country, city FROM orders;
EXPLAIN SELECT * FROM orders WHERE country = 'PT' AND city = 'Lisbon';
ANALYZE orders;
SELECT dependencies FROM pg_stats_ext WHERE statistics_name = 'orders_dep';
EXPLAIN SELECT * FROM orders WHERE country = 'PT' AND city = 'Lisbon';
EXPLAIN SELECT * FROM orders WHERE country = 'ES' AND city = 'Lisbon';
DROP STATISTICS orders_dep;

\echo '### 4. mcv: the most common (country, city) pairs and their frequencies'
CREATE STATISTICS orders_mcv (mcv) ON country, city FROM orders;
ANALYZE orders;
SELECT array_length(most_common_vals, 1) AS mcv_items FROM pg_stats_ext WHERE statistics_name = 'orders_mcv';
EXPLAIN SELECT * FROM orders WHERE country = 'PT' AND city = 'Lisbon';
EXPLAIN SELECT * FROM orders WHERE country = 'ES' AND city = 'Lisbon';
DROP STATISTICS orders_mcv;

\echo '### 5. ndistinct: how many (city, postcode) groups there are'
CREATE STATISTICS orders_nd (ndistinct) ON city, postcode FROM orders;
ANALYZE orders;
SELECT n_distinct FROM pg_stats_ext WHERE statistics_name = 'orders_nd';
EXPLAIN SELECT city, postcode, count(*) FROM orders GROUP BY city, postcode;
DROP STATISTICS orders_nd;

\echo '### 6. no kind listed builds all three (ANALYZE timed without and with them)'
ANALYZE orders;
CREATE STATISTICS orders_country_city ON country, city FROM orders;
CREATE STATISTICS orders_city_postcode ON city, postcode FROM orders;
ANALYZE orders;
SELECT statistics_name, kinds FROM pg_stats_ext WHERE tablename = 'orders' ORDER BY 1;
EXPLAIN SELECT * FROM orders WHERE country = 'PT' AND city = 'Lisbon';
EXPLAIN SELECT * FROM orders WHERE country = 'ES' AND city = 'Lisbon';
EXPLAIN SELECT city, postcode, count(*) FROM orders GROUP BY city, postcode;
DROP STATISTICS orders_country_city, orders_city_postcode;
