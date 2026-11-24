# How Stale PostgreSQL Statistics Made a Query 580 Times Slower

Code and raw numbers for part 3 of Slow Postgres. The article is [on HackerNoon](https://hackernoon.com/how-stale-postgresql-statistics-made-a-query-580-times-slower).

![The endpoint query timed every 5 seconds around a backfill](charts/hero.svg)

Everything ran on PostgreSQL 18.7 in Docker on a 4 vCPU EPYC cloud VM with 8 GB RAM, with autovacuum at its defaults, and then again on PostgreSQL 17.12 on the same VM for comparison. Files ending in `-pg18` and `-pg17` hold each version's output. Specs are in [bench/machines.md](bench/machines.md).

- A backfill set 463,418 of 5 million orders to `archived`, a status ANALYZE had never seen. The planner kept estimating 1 row and walked the status index for a one-customer query: 29.0 ms per call (median of 52 samples) against 0.05 ms after ANALYZE. Under pgbench it was 112 against 180,353 queries a second. PostgreSQL 17: 29.8 ms, 118 and 188,180.
- 463,418 changed rows is 9.3% of the table, under autovacuum's line of 50 + 10% = 500,040, a formula PostgreSQL 18 didn't change. Autovacuum analyzed the table 1 second after 40,000 more rows changed (60 seconds on 17: it depends on where the one-minute naptime is). A manual ANALYZE took 190 ms.
- With `autovacuum_analyze_scale_factor = 0.01` the line was 54,090 rows, and a 60,000-row update was analyzed 43 seconds later (42 on 17).
- Before ANALYZE saw 400,000 new rows: the row count was scaled from the current page count (5,358,467 against 5,400,000), a range past the histogram got 536 rows against 400,000 without an index and 44,291 with one, and a temp table nobody analyzed was guessed at 187,200 rows for 400,000 and 936 against 120,138 for one status. 17's estimates were within 1% of these.
- PostgreSQL 18 scales the insert vacuum threshold by the unfrozen share of the table. Nothing was frozen in the main run, so the line was about 1,002,000 on both versions. After `VACUUM (FREEZE)` (`07_frozen_insert.sql`) 18's line was 1,000 rows and autovacuum vacuumed the table 19 seconds after a 400,000-row insert; 17's line was 1,001,000 and nothing ran for 3 minutes. Neither analyzed it, so the new dates stayed at about 540 rows against 400,000.
- Correlated `country` and `city`: 1,650 rows against 81,000 with fresh statistics. `dependencies` gave 75,574 but also 75,574 for a combination with 0 rows, `mcv` gave 79,919 and 1, and `ndistinct` took `GROUP BY city, postcode` from 423,444 groups to 20,156 (actual 20,000). 17 came within 10% of each.
- What 18 changes in the output: EXPLAIN ANALYZE prints `actual rows` with two decimals, `Index Searches` and `Buffers` by default, and ANALYZE VERBOSE adds buffer, WAL and CPU lines.

## Run it yourself

You need Docker and Python 3. One command runs everything for one version in fresh containers and removes them afterwards, about 20 minutes:

```sh
sh bench/run.sh 18      # or 17; `sh bench/run.sh 18 07` runs only the frozen-table test
```

Or by hand, in order on one container: each script starts from what the previous one left.

```sh
docker run -d --name sp03-pg18 --shm-size=1g -e POSTGRES_HOST_AUTH_METHOD=trust postgres:18 \
  -c shared_buffers=1GB -c jit=off -c max_parallel_workers_per_gather=0 -c log_autovacuum_min_duration=0
docker exec -i sp03-pg18 psql -U postgres < bench/01_setup.sql        # 5M orders, about 620 MB with indexes
docker exec -i sp03-pg18 psql -U postgres < bench/02_estimates.sql

cd bench
OUT=timeline-mine python3 03_timeline.py sp03-pg18   # backfill against a live autovacuum, about 10 minutes
cd ..

docker exec -i sp03-pg18 psql -U postgres < bench/04_bulk_load.sql    # waits 2 minutes at the end
docker exec -i sp03-pg18 psql -U postgres < bench/05_extended.sql
docker exec -i sp03-pg18 psql -U postgres < bench/06_scale_factor.sql # waits up to 3 minutes for autovacuum
docker logs sp03-pg18 2>&1 | grep -A5 'automatic analyze'
```

`07_frozen_insert.sql` needs a fresh database with only `01_setup.sql` loaded, so run it on a second container.

Each `.out` file is the output I got from the script with the same name, on the version in its suffix. ANALYZE samples at random, so your `pg_stats` and estimates will be close to mine but not equal. `bench/pg17-2026-11-13/` is an earlier PostgreSQL 17 run of scripts 01 to 06.

The charts are plain SVG built with Node, no packages: `cd charts && node hero.js && node blindspots.js && node extended.js` draws them from the PostgreSQL 18 run; add `17` to any of them for the 17 run (`hero-pg17.svg` and so on).
