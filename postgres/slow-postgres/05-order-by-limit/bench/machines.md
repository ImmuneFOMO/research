# Machines

Everything in this folder ran on one machine. Settings: `shared_buffers=1GB`, `jit=off`, `max_parallel_workers_per_gather=0` (the same as part 2). The last lines of each `01_setup-pg*.out` list the settings as the server reported them. Plans, row counts and page counts don't depend on the machine; the milliseconds do.

## instabox `offload`

- Cloud VM (Firecracker on KVM), 4 vCPU AMD EPYC, 7.8 GiB RAM, no swap
- Debian GNU/Linux 13 (trixie), kernel 6.18.60-instabox, clocksource `tsc`, Docker 29.8.2
- PostgreSQL 19.0 (Debian 19.0-2.pgdg13+1), Docker image `postgres:19`, `postgres@sha256:4ea94de574c17f0372722806c949757050fbb1cd7648410fe45d6bba275cc00e`. Defaults: `jit=off` (new in 19), `data_checksums=on`, `io_method=worker`, `effective_io_concurrency=16`, `timing_clock_source=auto (tsc)`
- PostgreSQL 18.7 (Debian 18.7-1.pgdg13+5), Docker image `postgres:18`, `postgres@sha256:64c8b0d31e4ab6ea665e8426ea406a94bf52de3c05b3a4a8bf713704eefa9328`. Defaults that differ from 17: `data_checksums=on`, `io_method=worker`, `effective_io_concurrency=16`
- PostgreSQL 17.12 (Debian 17.12-1.pgdg13+1), Docker image `postgres:17`, `postgres@sha256:97fb53376be3e4fb1a8a61421daa69dcc3bf2fa39bda3259f5245f9a455af1a9`. `data_checksums=off`, `effective_io_concurrency=1`
- 2026-12-11, 17:42 to 17:58 UTC: `sh run.sh 19`, then `sh run.sh 18`, then `sh run.sh 17`, each in its own fresh container (`sp05-pg19`, `sp05-pg18`, `sp05-pg17`), never two at once. `run.sh` runs `01_setup.sql`, `bench.py`, `03_pagination.sql`, `04_late_commit.sh` and `05_nulls_last.sql` in order and removes the container. The only other container on the VM was an idle Bugsink
- The table and its five indexes take 650 MB and fit in `shared_buffers`; `bench.py` prewarms them with `pg_prewarm`, so every timed run reads from memory and 18/19's asynchronous I/O has nothing to do
- Times in `bench-*.json` are psql's `\timing` for the plain query. `bench.py` runs its whole script three times; in each round every query gets 2 untimed runs and 15 timed ones back to back, result rows sent to `/dev/null`. `plain_ms_median` pools the 45 timed runs, `plain_ms_round_medians` has each round's median. They include the round trip from psql to the server inside the container, a few hundredths of a millisecond
- Files: `01_setup-pg19.out`, `bench-pg19.*`, `03_pagination-pg19.out`, `04_late_commit-pg19.out`, `05_nulls_last-pg19.out`, and the same five with `-pg18` and `-pg17`

All three versions load the same rows. Country, status and timestamps come from id arithmetic, and the counts in all three `01_setup-pg*.out` match line for line. `amount_cents` comes from `random()` after `setseed(0.5)`: `SELECT setseed(0.5); SELECT sum((random() * 20000)::int), md5(string_agg((random() * 20000)::int::text, ',')) FROM generate_series(1, 1000000);` returned `10004013106` and `13d8d7a5242f60f294325c2553a6a2d4` on 19.0, 18.7 and 17.12. ANALYZE samples at random on its own, so the estimates differ a little between runs and versions (paid orders: 27,917 on 19, 28,062 on 18, 28,090 on 17, 27,930 real).

All 81 timed queries got the same plan and the same row counts on all three versions. 19.0 ran the Seq Scans, the 4,971,251-row walk and deep OFFSET pages 5 to 10% faster than 18.7 and more against 17.12 (`offset_100000`: 292 ms on 19 vs 320 ms on 18 and 326 ms on 17; `both.queue_oldest`: 392 ms vs 416 ms and 429 ms; `no_index.latest`: 440 ms vs 463 ms and 481 ms; 2,000-page OFFSET export: 5.3 s vs 5.9 s and 6.5 s). The bitmap scans were within about 3%, and the keyset walks no faster (`keyset_or_10000`: 47 ms vs 46 ms and 48 ms; 100,000-page `(created_at, id)` walk: 6.1 s vs 6.0 s and 6.0 s). Back-to-back runs on a shared cloud VM, so read gaps this size as indicative. 19.0's `timing_clock_source=auto (tsc)` also cuts `EXPLAIN (ANALYZE)` timing overhead roughly in half (`offset_100000` execution time: 399 ms on 19 vs 565 ms on 18 and 576 ms on 17), though plain `\timing` medians don't include that instrumentation.

Two systematic buffer-count differences appear across the three versions:

- Backward plain index scans on 17 vs 18 and 19: 17 counts about one more buffer per index leaf page, 79,797 against 60,640 for a full backward walk, because before 18 a backward scan went back to the page it had just read to find its left sibling (commit [1bd4bc85c](https://postgr.es/c/1bd4bc85c), 2024-10-18, in 18 and 19, not in 17; [pgsql-hackers thread](https://www.postgresql.org/message-id/CAH2-Wzn2uKRpjhhke8JUauiHjaCRgZKhM4eKUfzY4WTSuYsspw@mail.gmail.com)). Forward scans count the same, and so does the index-only scan itself in `deferred_*`: 17 drops the pin on a leaf page only for plain index scans, so only those read the page again.
- Nested-loop index rescans on 19 vs 17 and 18: in `deferred_*`, the inner `Index Scan using orders_pkey` fetches 50 consecutive orders (`loops=50`) that sit on one heap page (two at page 100). On 17 and 18, `heapam_index_fetch_reset` dropped the heap page pin between rescans, counting 200 buffers for the inner node (19,362 total at page 100,000). On 19, commit [2d3490dd9](https://postgr.es/c/2d3490dd9) (2026-04-04) keeps the heap buffer pin across index scan resets, counting 151 buffers (19,313 total at page 100,000, 49 fewer; 48 fewer at page 100 where the 50 rows span two heap pages).

A side check from the November run, not in the article: some sub-millisecond psql medians differ between versions in either direction by up to 0.1 ms (in November, the partial-index queue query was 0.16 ms on 18 and 0.06 on 17; in this run it is 0.06 ms on all three). `pgbench -n -c 1 -T 10` on the same query in a fresh container per version gave 0.045 ms on 18 and 0.067 ms on 17, so that gap is psql timing noise.

## Earlier runs

- `run-2026-11-pg18.7/` holds the 2026-11-17 run on the same VM with PostgreSQL 18.7 (`postgres@sha256:2ea8630df176ad090ec92136dee850397c5af8781e4bcf2e4162593691c61bbc`) and 17.12 (`postgres@sha256:0d938e975177bef9f1f61f3f9dbcf2e0aa0a139568f66d3415ed8892eb97f6ac`), before 19 went GA.
- `first-run-2026-11-13/` holds the first run, on the same VM with the same `postgres:17` and an older `postgres:18` image (`postgres@sha256:b9f6b8ff03b62f3cfd9d9ba3fe56226a9991c79d3fb46fd46536263bf02be553`, also 18.7). The article was then written against 17.12. `bench.py` ran one round of 15 per query, and `01_setup.sql` didn't print the settings. The data is the same.

No other machine was used for this part: every comparison here is between plans on the same data, and the page counts behind them are the same anywhere.
