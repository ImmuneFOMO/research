-- Slow Postgres part 3: five million orders with a shipping address.
-- Run on an empty database. Same rows on every machine: customers, cities and postcodes come from
-- id arithmetic, status and amount from setseed. ANALYZE samples at random, so your pg_stats will
-- differ from mine by a little.
\timing on
SELECT version();
SELECT name, setting FROM pg_settings
WHERE name IN ('shared_buffers', 'jit', 'max_parallel_workers_per_gather', 'data_checksums', 'io_method',
               'effective_io_concurrency', 'default_statistics_target', 'autovacuum_naptime',
               'autovacuum_analyze_threshold', 'autovacuum_analyze_scale_factor', 'autovacuum_vacuum_threshold',
               'autovacuum_vacuum_scale_factor', 'autovacuum_vacuum_max_threshold',
               'autovacuum_vacuum_insert_threshold', 'autovacuum_vacuum_insert_scale_factor')
ORDER BY name;
SET max_parallel_workers_per_gather = 0;
SELECT setseed(0.33);

DROP TABLE IF EXISTS orders, cities;

-- postcode slots 0..19999 by city: the postcode decides the city and the city decides the country
CREATE TABLE cities (country text, city text, lo int, hi int);
INSERT INTO cities VALUES
  ('US', 'New York',       0, 2400), ('US', 'Los Angeles', 2400, 4000), ('US', 'Chicago',   4000, 5000),
  ('US', 'Austin',      5000, 5600), ('GB', 'London',      5600, 7600), ('GB', 'Manchester', 7600, 8200),
  ('GB', 'Leeds',       8200, 8600), ('DE', 'Berlin',      8600, 10200), ('DE', 'Munich',   10200, 11000),
  ('DE', 'Hamburg',    11000, 11600), ('FR', 'Paris',     11600, 13200), ('FR', 'Lyon',     13200, 13600),
  ('ES', 'Madrid',     13600, 14800), ('ES', 'Barcelona', 14800, 15600), ('ES', 'Valencia', 15600, 16000),
  ('PT', 'Lisbon',     16000, 16300), ('PT', 'Porto',     16300, 16400), ('NL', 'Amsterdam', 16400, 17200),
  ('PL', 'Warsaw',     17200, 18000), ('BR', 'Sao Paulo', 18000, 19200), ('IN', 'Bengaluru', 19200, 20000);

CREATE TABLE orders (
  id           bigint PRIMARY KEY,
  customer_id  int NOT NULL,
  status       text NOT NULL,
  amount_cents int NOT NULL,
  created_at   timestamptz NOT NULL,
  country      text NOT NULL,
  city         text NOT NULL,
  postcode     text NOT NULL
);

-- 7919 is coprime with 1,000,000: every customer gets exactly 5 orders, about a million rows apart.
-- One shipping address per customer: 761 is coprime with 20,000, so each of the 20,000 postcodes
-- gets 50 customers.
INSERT INTO orders
SELECT s.g, s.cust,
       CASE WHEN s.r < 0.80 THEN 'delivered' WHEN s.r < 0.88 THEN 'shipped' WHEN s.r < 0.94 THEN 'paid'
            WHEN s.r < 0.98 THEN 'cancelled' ELSE 'refunded' END,
       (random() * 20000)::int,
       timestamptz '2025-01-01 00:00:00+00' + s.g * interval '11 seconds',
       c.country, c.city, lpad(s.slot::text, 5, '0')
FROM (SELECT g, 1 + (g * 7919) % 1000000 AS cust, ((1 + (g * 7919) % 1000000) * 761) % 20000 AS slot, random() AS r
      FROM generate_series(1::bigint, 5000000) AS g) AS s
JOIN cities AS c ON s.slot >= c.lo AND s.slot < c.hi;

CREATE INDEX orders_customer_id_idx ON orders (customer_id);
CREATE INDEX orders_status_idx ON orders (status);
VACUUM (ANALYZE) orders;

SELECT relname, relpages, reltuples::bigint, pg_size_pretty(pg_relation_size(oid)) AS size
FROM pg_class WHERE relname IN ('orders', 'orders_pkey', 'orders_customer_id_idx', 'orders_status_idx') ORDER BY relname;
SELECT status, count(*) FROM orders GROUP BY 1 ORDER BY 2 DESC;
SELECT min(created_at), max(created_at) FROM orders;
SELECT country, city, count(*) FROM orders WHERE country = 'PT' GROUP BY 1, 2 ORDER BY 3 DESC;
SELECT count(DISTINCT customer_id) AS customers, count(DISTINCT city) AS cities, count(DISTINCT postcode) AS postcodes,
       count(DISTINCT (city, postcode)) AS city_postcode_pairs
FROM orders;
