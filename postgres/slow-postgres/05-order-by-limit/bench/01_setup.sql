-- Slow Postgres part 5: five million orders for ORDER BY and LIMIT.
-- Run on an empty database. Country and status come from id arithmetic, so every count is exact on any machine.
\timing on
SET max_parallel_workers_per_gather = 0;
SELECT setseed(0.5);

DROP TABLE IF EXISTS orders;

CREATE TABLE orders (
  id           bigint PRIMARY KEY,
  country      text NOT NULL,
  status       text NOT NULL,
  amount_cents int NOT NULL,
  created_at   timestamptz NOT NULL
);

-- One order every 6 seconds through 2026, inserted in time order like a real orders table.
-- 7919 is coprime with 100,000, so every block of 100,000 ids holds each country slot once: the shares are exact
-- and spread evenly through the table.
-- Status follows the order's age, the way a real lifecycle does: the newest 300 are pending, the newest 2 days paid
-- (waiting to ship), the last 14 days shipped, everything older delivered or refunded. 1 in 50 is cancelled at any age.
-- Every 50,000 orders a marketplace import inserts 500 orders in one transaction, so they share one now().
INSERT INTO orders
SELECT g, c.country,
       CASE WHEN g % 50 = 7 THEN 'cancelled'
            WHEN 5000000 - g < 300 THEN 'pending'
            WHEN 5000000 - g < 28800 THEN 'paid'
            WHEN 5000000 - g < 201600 THEN 'shipped'
            WHEN g % 50 IN (11, 29) THEN 'refunded'
            ELSE 'delivered' END,
       (random() * 20000)::int,
       timestamptz '2026-01-01 00:00:00+00'
         + (CASE WHEN g % 50000 < 500 THEN g - g % 50000 ELSE g END) * interval '6 seconds'
FROM generate_series(1::bigint, 5000000) AS g
JOIN (VALUES
  ('US',     0, 40000),
  ('GB', 40000, 60000),
  ('DE', 60000, 75000),
  ('FR', 75000, 85000),
  ('ES', 85000, 92000),
  ('NL', 92000, 96000),
  ('PL', 96000, 98000),
  ('PT', 98000, 99000),
  ('IE', 99000, 99500),
  ('AT', 99500, 99800),
  ('BE', 99800, 99900),
  ('NO', 99900, 99950),
  ('IS', 99950, 99970),
  ('MT', 99970, 99990),
  ('LU', 99990, 100000)
) AS c(country, lo, hi)
  ON (g * 7919) % 100000 >= c.lo AND (g * 7919) % 100000 < c.hi;

-- the sort index, the two filter indexes, and a partial index for the shipping queue
CREATE INDEX orders_created_id_idx   ON orders (created_at, id);
CREATE INDEX orders_country_idx      ON orders (country);
CREATE INDEX orders_status_idx       ON orders (status);
CREATE INDEX orders_paid_created_idx ON orders (created_at) WHERE status = 'paid';

-- statistics target 10000 samples 3 million rows, so the country and status frequencies come out almost exact
ALTER TABLE orders ALTER COLUMN country SET STATISTICS 10000, ALTER COLUMN status SET STATISTICS 10000;
VACUUM (ANALYZE) orders;

SELECT relname, relpages, reltuples::bigint, pg_size_pretty(pg_relation_size(oid)) AS size
FROM pg_class WHERE relname LIKE 'orders%' AND relkind IN ('r', 'i') ORDER BY relname;
SELECT country, count(*), round(100.0 * count(*) / 5000000, 2) AS pct FROM orders GROUP BY 1 ORDER BY 2 DESC;
SELECT status, count(*), round(100.0 * count(*) / 5000000, 3) AS pct, min(created_at), max(created_at) FROM orders GROUP BY 1 ORDER BY 2 DESC;
SELECT count(*) AS orders_sharing_a_timestamp, count(DISTINCT created_at) AS timestamps
FROM orders WHERE created_at IN (SELECT created_at FROM orders GROUP BY 1 HAVING count(*) > 1);
SELECT attname, n_distinct, correlation FROM pg_stats WHERE tablename = 'orders' AND attname IN ('country', 'status', 'created_at') ORDER BY 1;
SELECT most_common_vals, most_common_freqs FROM pg_stats WHERE tablename = 'orders' AND attname = 'status';
SELECT name, setting FROM pg_settings
WHERE name IN ('shared_buffers', 'jit', 'max_parallel_workers_per_gather', 'data_checksums', 'io_method', 'effective_io_concurrency') ORDER BY 1;
SELECT version();
