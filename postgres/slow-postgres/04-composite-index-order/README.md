# Postgres 18 skip scan turns 393 ms into 2.4 ms for one column order only

Code and raw numbers for part 4 of Slow Postgres. The article is [on HackerNoon](https://hackernoon.com/postgres-18-skip-scan-turns-393-ms-into-24-ms-for-one-column-order-only).

![Five queries against (status, created_at) and (created_at, status) on PostgreSQL 18](charts/hero.svg)

Everything ran on an M3 Max laptop with PostgreSQL 18.7 and, side by side, 17.7, both from Homebrew, ten million orders, all of it in shared_buffers. Both versions loaded the same rows. Each time is the median of 35 plain runs (7 runs in each of 5 rounds that alternated between 18 and 17). Specs are in [bench/machines.md](bench/machines.md).

- `status = 'failed'` and the last 7 days: `(status, created_at)` read 19 index pages for the 4,031 rows, `(created_at, status)` read 787, on both versions. With the heap, 1.1 ms against 4.5 on 18 (1.1 against 5.7 on 17).
- One day of orders on `(status, created_at)`: a Seq Scan of 393 ms on 17; on 18 a skip scan with 7 index searches and 808 pages, 2.4 ms.
- Pending orders on `(created_at, status)` stay a Seq Scan on 18, since `created_at` has ten million values to skip through: 295 ms on 18, 396 on 17, against 6.6 and 6.5 on `(status, created_at)`. Same 74,075 pages; 18 runs this Seq Scan about a quarter faster, and the Seq Scan with the `created_at` filter about as fast as 17.
- Skip scan sweep on 18, one day from an index on `(x, created_at)`: 4, 100, 1,000, 10,000 and 20,000 values of x took 2.4, 2.7, 4.3, 19 and 33 ms. At 50,000, 100,000 and 200,000 the planner chose a Seq Scan (428, 386, 363 ms), because the estimated `n_distinct` of x (48,944 and up) is above the index's 38,506 pages, where `btcostestimate` stops counting on skips. Forced onto the index, they took 118, 107 and 105 ms (59, 59 and 1 index searches). 17 used a Seq Scan for all eight, 390 to 432 ms.
- `status IN ('failed', 'pending') ORDER BY created_at DESC LIMIT 50` took 357 ms on `(status, created_at)` on 18 (381 on 17), a bitmap scan over every page of the table and a Sort of 210,000 rows, and 0.8 ms on `(created_at, status)`.
- Two single-column indexes (280 MB against 305 MB for one composite) answered every query, at 12, 54 and 60 ms for the 7, 30 and 90 day windows where `(status, created_at)` took 1.1, 5.4 and 17 ms. Neither version chose a BitmapAnd on its own; forced, it took 12, 26 and 92 ms on 18.

## Run it yourself

You need Python 3 and a PostgreSQL 17 or 18 install. `shared_buffers` has to hold about 3.7 GB of table and indexes, so the script sets it to 5 GB. `run.sh` makes a throwaway cluster with `initdb`, loads the data, runs everything and stops the cluster:

```sh
cd bench
./run.sh /opt/homebrew/opt/postgresql@18/bin 5504 /tmp/pglab4-18
./run.sh /opt/homebrew/opt/postgresql@17/bin 5514 /tmp/pglab4-17
rm -rf /tmp/pglab4-18 /tmp/pglab4-17 /tmp/pglab4-18.log /tmp/pglab4-17.log
```

It writes `01_setup-pgNN.out` (10M orders and the four indexes, plus a checksum of the amounts that should match on every version), `02_skip_setup-pgNN.out` (seven more `(x, created_at)` indexes for the skip scan test and their `n_distinct`), `03_index_order-pgNN.out`, then `ROUNDS` (default 3) runs of `bench.py` into `rounds/` and `bench-pgNN.json`, which `combine.py` pools from them.

`bench.py` runs every index set in `queries.py`. For each one it drops the other indexes inside a transaction, runs `EXPLAIN (ANALYZE, BUFFERS)` once and the plain query 2 + 7 times, and rolls back, so nothing is rebuilt. `DROP INDEX` takes an `ACCESS EXCLUSIVE` lock on the table and holds it until the rollback, blocking even plain `SELECT`s, so run it on a lab copy, never on a live table. Point it at any server with `PSQL="psql -h ... -p ... -U ..." OUT=rounds/bench-pg18-r1 python3 bench.py`.

My files: `rounds/bench-pgNN-rK.out` holds every plan of round K, `rounds/bench-pgNN-rK.json` its timings. I ran `run.sh` once per version to load the data, then five rounds by hand, alternating 18 and 17, and pooled them with `python3 combine.py 18 17`. `first-run-2026-11-13/` is an earlier run on 17.7 and 18.6 with fewer skip scan indexes; nothing in the article comes from it.

The charts are plain SVG built with Node, no packages: `cd charts && node hero.js && node pages.js && node skip.js && node bitmap.js`.
