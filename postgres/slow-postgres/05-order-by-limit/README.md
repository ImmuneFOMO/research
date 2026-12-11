# Postgres read 4,971,251 rows to return 50: ORDER BY and LIMIT matter more than your filter

Code and raw numbers for part 5 of Slow Postgres. The article link goes here once it's live.

![Oldest first read 4,971,251 rows to return 50](charts/hero.svg)

Everything ran on a 4 vCPU EPYC cloud VM with 8 GB RAM: PostgreSQL 19.0 in Docker, then 18.7 and 17.12 each in a fresh container for the side-by-side runs. Five million orders, all of it in shared_buffers. Specs are in [bench/machines.md](bench/machines.md). The numbers below are from 19.0.

- `WHERE status = 'paid' ORDER BY created_at LIMIT 50`: Postgres walked the `(created_at, id)` index expecting to stop after 8,955 rows, because it estimated 27,917 of 5 million orders as paid. They are all from the last two days, so it read 4,971,251 rows: 392 ms (416 ms on 18, 429 ms on 17). Newest first, the same plan read 351 rows in 0.09 ms. A partial index on paid orders: 0.06 ms.
- The newest 50 orders from one country: walking the `created_at` index took 0.07 ms for the US (40% of orders), against 413 ms through the `country` index and a sort. The sort index stayed ahead down to 0.3% of the table (Austria: 1.2 ms against 12.2 ms); at 0.1% (Belgium) the country index was faster (3.2 ms against 3.8 ms).
- `ORDER BY created_at DESC NULLS LAST` on a NOT NULL column skipped the index: 441 ms, a Seq Scan and a sort.
- `LIMIT 50 OFFSET n`: page 1,000 took 2.6 ms, page 10,000 took 29 ms, page 100,000 took 292 ms (320 ms on 18, 326 ms on 17). Running the OFFSET on an index-only scan first: 252 ms and 19,313 buffers at page 100,000 (19,362 buffers on 18 and 17).
- Keyset with `(created_at, id) < ($1, $2)`: 0.07 to 0.08 ms and 4 to 6 buffers on every page. Written as `created_at < $1 OR (created_at = $1 AND id < $2)` it read 499,950 rows at page 10,000: 47 ms, on 17, 18 and 19 alike.
- Paging through all 5 million orders: `created_at < $1` never returned 45,000 of them, `created_at <= $1` got stuck at page 1,013, `(created_at, id)` returned all of them.

PostgreSQL 19.0, 18.7 and 17.12 picked the same plan and the same row counts for all 81 timed queries. 19.0 ran the Seq Scans, the 4,971,251-row walk and deep OFFSET pages 5 to 10% faster than 18.7 (more against 17.12), and the keyset walks no faster. Two buffer-count differences show up: 19.0 keeps the heap page pin across nested-loop index rescans, saving 49 buffers on the index-only OFFSET workaround (19,313 against 19,362 on 18 and 17 at page 100,000); and 17.12 still counts about one more buffer per index leaf page on plain backward index scans (79,797 for OFFSET page 100,000, against 60,640 on 18 and 19).

## Run it yourself

You need Docker and Python 3. `run.sh` takes the major version, starts a fresh `postgres:<version>` container with `shared_buffers=1GB`, `jit=off` and `max_parallel_workers_per_gather=0`, loads five million orders (about 650 MB with indexes), runs every script in order and removes the container. About five minutes per version:

```sh
cd bench
sh run.sh 19     # writes 01_setup-pg19.out, bench-pg19.*, 03_pagination-pg19.out, ...
sh run.sh 18     # the same with -pg18
sh run.sh 17     # the same with -pg17
```

Without Docker, start a PostgreSQL cluster with the same three settings, load the SQL with `psql`, and point `bench.py` at it:

```sh
psql -h 127.0.0.1 -p 5505 -U postgres -f 01_setup.sql
PSQL="psql -h 127.0.0.1 -p 5505 -U postgres" OUT=bench-mine python3 bench.py
psql -h 127.0.0.1 -p 5505 -U postgres -f 03_pagination.sql
```

`bench.py` runs every index set in `queries.py`. For each one it drops the other indexes inside a transaction, runs `EXPLAIN (ANALYZE, BUFFERS)` once and the plain query 2 + 15 times, and rolls back; the whole script runs `ROUNDS` times (default 3) and the medians pool all rounds. `DROP INDEX` holds a lock on the whole table until the rollback, so run it on a lab copy. `04_late_commit.sh` uses two Docker sessions and its own small table, which it drops at the end.

Each `.out` file is the output I got from the script with the same name, `-pg19`, `-pg18` and `-pg17` for the three versions. `run-2026-11-pg18.7/` keeps the November 2026 18.7/17.12 run, and `first-run-2026-11-13/` keeps the first run, from before the article moved to 18.

The charts are plain SVG built with Node from the 19.0 files, no packages: `cd charts && node hero.js && node crossover.js && node pages.js && node cursor.js`.
