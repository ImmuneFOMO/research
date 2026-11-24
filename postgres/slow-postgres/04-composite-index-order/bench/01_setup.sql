-- Slow Postgres part 4: ten million orders over 347 days, inserted in time order.
-- Run on an empty database. Same rows on every machine: status comes from id arithmetic, amounts from setseed.
\timing on
SET max_parallel_workers_per_gather = 0;
SELECT setseed(0.42);

DROP TABLE IF EXISTS orders;

CREATE TABLE orders (
  id           bigint PRIMARY KEY,
  customer_id  int NOT NULL,
  status       text NOT NULL,
  amount_cents int NOT NULL,
  created_at   timestamptz NOT NULL
);

-- one order every 3 seconds from 2026-01-01, so 28,800 a day and the heap is in created_at order.
-- 761 is coprime with 1000, so every block of 1,000 ids holds exactly
-- 1 pending (0.1%), 20 failed (2%), 50 refunded (5%) and 929 paid orders, spread evenly in time.
INSERT INTO orders
SELECT g,
       1 + (g * 7919) % 200000,
       CASE WHEN (g * 761) % 1000 < 1  THEN 'pending'
            WHEN (g * 761) % 1000 < 21 THEN 'failed'
            WHEN (g * 761) % 1000 < 71 THEN 'refunded'
            ELSE 'paid' END,
       (random() * 20000)::int,
       timestamptz '2026-01-01 00:00:00+00' + g * interval '3 seconds'
FROM generate_series(1::bigint, 10000000) AS g;

-- the four indexes the article compares; bench.py hides all but one set per run
CREATE INDEX orders_status_created_idx ON orders (status, created_at);
CREATE INDEX orders_created_status_idx ON orders (created_at, status);
CREATE INDEX orders_status_idx         ON orders (status);
CREATE INDEX orders_created_idx        ON orders (created_at);

VACUUM (ANALYZE) orders;

SELECT relname, relpages, reltuples::bigint, pg_size_pretty(pg_relation_size(oid)) AS size, pg_relation_size(oid) AS bytes
FROM pg_class
WHERE relname IN ('orders', 'orders_pkey', 'orders_status_created_idx', 'orders_created_status_idx', 'orders_status_idx', 'orders_created_idx')
ORDER BY relname;
SELECT status, count(*) FROM orders GROUP BY 1 ORDER BY 2 DESC;
SELECT min(created_at), max(created_at) FROM orders;
-- fingerprint of the random amounts: the same on every version and machine if the rows are the same
SELECT sum(amount_cents::bigint) AS amount_sum, sum(id::numeric * amount_cents) AS weighted_sum FROM orders;
