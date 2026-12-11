-- Slow Postgres part 5: what each kind of pagination returns, and what a whole walk costs. Run after 01_setup.sql.
-- Pages are fetched with EXECUTE ... USING, so each one is planned with its real cursor values, like a query sent by an app.
SET timezone = 'UTC';
SET max_parallel_workers_per_gather = 0;

\echo ### 1. One marketplace import: 500 orders with one created_at
SELECT created_at, count(*), min(id), max(id) FROM orders
WHERE created_at = (SELECT created_at FROM orders WHERE id = 4950000) GROUP BY 1;

\echo ### 2. Every page, 50 at a time, with three cursors
CREATE TEMP TABLE seen (id bigint);
DO $$
DECLARE r record; ts timestamptz; cid bigint; pages int; total bigint; t0 timestamptz; prev bigint[];
  n_orders bigint := (SELECT count(*) FROM orders);
BEGIN
  -- created_at alone, strictly older than the last row
  ts := 'infinity'; pages := 0; total := 0; t0 := clock_timestamp();
  LOOP
    EXECUTE 'SELECT count(*) AS n, min(created_at) AS last_ts
             FROM (SELECT id, created_at FROM orders WHERE created_at < $1 ORDER BY created_at DESC LIMIT 50) p'
      INTO r USING ts;
    EXIT WHEN r.n = 0;
    pages := pages + 1; total := total + r.n; ts := r.last_ts;
  END LOOP;
  RAISE NOTICE 'created_at < cursor: % pages, % rows returned, % of % orders never returned, % ms',
    pages, total, n_orders - total, n_orders, round(extract(epoch FROM clock_timestamp() - t0) * 1000);

  -- created_at alone, older or equal: stops when a page comes back identical to the one before
  ts := 'infinity'; pages := 0; total := 0; prev := NULL;
  LOOP
    EXECUTE 'SELECT count(*) AS n, min(created_at) AS last_ts, array_agg(id ORDER BY created_at DESC, id DESC) AS ids
             FROM (SELECT id, created_at FROM orders WHERE created_at <= $1 ORDER BY created_at DESC LIMIT 50) p'
      INTO r USING ts;
    IF r.ids = prev THEN
      RAISE NOTICE 'created_at <= cursor: page % is the same 50 rows as page %, ids % to %, created_at %; it never gets past them',
        pages + 1, pages, r.ids[1], r.ids[50], r.last_ts;
      EXIT;
    END IF;
    EXIT WHEN r.n = 0;
    INSERT INTO seen SELECT unnest(r.ids);
    pages := pages + 1; total := total + r.n; ts := r.last_ts; prev := r.ids;
  END LOOP;
  RAISE NOTICE 'created_at <= cursor: % pages, % rows returned, % distinct, % returned twice',
    pages, total, (SELECT count(DISTINCT id) FROM seen), total - (SELECT count(DISTINCT id) FROM seen);

  -- (created_at, id): the tie-breaker
  ts := 'infinity'; cid := 0; pages := 0; total := 0; t0 := clock_timestamp();
  LOOP
    EXECUTE 'SELECT count(*) AS n, min(created_at) AS last_ts, (array_agg(id ORDER BY created_at, id))[1] AS last_id
             FROM (SELECT id, created_at FROM orders WHERE (created_at, id) < ($1, $2) ORDER BY created_at DESC, id DESC LIMIT 50) p'
      INTO r USING ts, cid;
    EXIT WHEN r.n = 0;
    pages := pages + 1; total := total + r.n; ts := r.last_ts; cid := r.last_id;
  END LOOP;
  RAISE NOTICE '(created_at, id) < cursor: % pages, % rows returned, % of % orders never returned, % ms',
    pages, total, n_orders - total, n_orders, round(extract(epoch FROM clock_timestamp() - t0) * 1000);
END $$;

\echo ### 3. The first 2,000 pages (100,000 orders) with OFFSET and with keyset, every column fetched
DO $$
DECLARE r record; ts timestamptz := 'infinity'; cid bigint := 0; t0 timestamptz; total bigint;
BEGIN
  t0 := clock_timestamp(); total := 0;
  FOR p IN 0..1999 LOOP
    EXECUTE 'SELECT count(*) AS n, sum(amount_cents) AS s, max(country) AS c, max(status) AS st
             FROM (SELECT id, country, status, amount_cents, created_at FROM orders ORDER BY created_at DESC, id DESC LIMIT 50 OFFSET $1) p'
      INTO r USING p * 50;
    total := total + r.n;
  END LOOP;
  RAISE NOTICE 'OFFSET: % rows in % ms', total, round(extract(epoch FROM clock_timestamp() - t0) * 1000);

  t0 := clock_timestamp(); total := 0;
  FOR p IN 0..1999 LOOP
    EXECUTE 'SELECT count(*) AS n, sum(amount_cents) AS s, max(country) AS c, max(status) AS st,
                    min(created_at) AS last_ts, (array_agg(id ORDER BY created_at, id))[1] AS last_id
             FROM (SELECT id, country, status, amount_cents, created_at FROM orders
                   WHERE (created_at, id) < ($1, $2) ORDER BY created_at DESC, id DESC LIMIT 50) p'
      INTO r USING ts, cid;
    total := total + r.n; ts := r.last_ts; cid := r.last_id;
  END LOOP;
  RAISE NOTICE 'keyset: % rows in % ms', total, round(extract(epoch FROM clock_timestamp() - t0) * 1000);
END $$;

\echo ### 4. OFFSET while orders come in: 20 new orders between page 1 and page 2
BEGIN;
CREATE TEMP TABLE page1 AS SELECT id, created_at FROM orders ORDER BY created_at DESC, id DESC LIMIT 50;
INSERT INTO orders SELECT 5000000 + g, 'US', 'pending', 1000, (SELECT max(created_at) FROM orders) + g * interval '1 second'
FROM generate_series(1, 20) AS g;
SELECT count(*) AS offset_page2_rows_already_on_page1
FROM (SELECT id FROM orders ORDER BY created_at DESC, id DESC LIMIT 50 OFFSET 50) p WHERE id IN (SELECT id FROM page1);
SELECT count(*) AS keyset_page2_rows_already_on_page1
FROM (SELECT o.id FROM orders o, (SELECT created_at, id FROM page1 ORDER BY created_at, id LIMIT 1) c
      WHERE (o.created_at, o.id) < (c.created_at, c.id) ORDER BY o.created_at DESC, o.id DESC LIMIT 50) p
WHERE id IN (SELECT id FROM page1);
ROLLBACK;

\echo ### 5. OFFSET while orders go away: 20 orders from page 1 deleted before page 2
BEGIN;
CREATE TEMP TABLE page1 AS SELECT id, created_at FROM orders ORDER BY created_at DESC, id DESC LIMIT 50;
CREATE TEMP TABLE page2 AS SELECT id FROM orders ORDER BY created_at DESC, id DESC LIMIT 50 OFFSET 50;
DELETE FROM orders WHERE id IN (SELECT id FROM page1 ORDER BY created_at DESC, id DESC LIMIT 20);
SELECT count(*) AS offset_page2_rows_never_shown
FROM page2 WHERE id NOT IN (SELECT id FROM orders ORDER BY created_at DESC, id DESC LIMIT 50 OFFSET 50);
SELECT count(*) AS keyset_page2_rows_never_shown
FROM page2 WHERE id NOT IN (
  SELECT o.id FROM orders o, (SELECT created_at, id FROM page1 ORDER BY created_at, id LIMIT 1) c
  WHERE (o.created_at, o.id) < (c.created_at, c.id) ORDER BY o.created_at DESC, o.id DESC LIMIT 50);
ROLLBACK;
