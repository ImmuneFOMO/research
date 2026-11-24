# Machines

All runs on 2026-11-17, on one machine. Plans, row counts and page counts don't depend on it; the milliseconds do.

## Mac: everything in this part

- Apple M3 Max, 14 cores (10 performance, 4 efficiency), 36 GB RAM
- macOS 26.6.2, Darwin 25.6.0
- PostgreSQL 18.7, Homebrew `postgresql@18`, native arm64 (`PostgreSQL 18.7 (Homebrew) on aarch64-apple-darwin25.6.0, compiled by Apple clang version 21.0.0`). The primary version: every headline number, plan and chart
- PostgreSQL 17.7, Homebrew `postgresql@17`, native arm64 (`... on aarch64-apple-darwin24.6.0, compiled by Apple clang version 17.0.0`), for the side-by-side runs. The newest 17 release is 17.12; Homebrew had 17.7 installed and I didn't upgrade it
- One throwaway cluster per version, made by `run.sh` with `initdb -E UTF8 --locale=en_US.UTF-8`, 18 on 127.0.0.1:5504 and 17 on 127.0.0.1:5514 (TCP only). Only one cluster ran at a time. Both loaded the same rows from `01_setup.sql`: the checksum of the random amounts at the end of `01_setup-pg17.out` and `01_setup-pg18.out` is identical (99990179221, 499935886161046842)
- Settings on both: `shared_buffers=5GB` (the table and all twelve indexes come to about 3.7 GB), `jit=off`, `max_parallel_workers_per_gather=0`, `max_wal_size=8GB`, everything else default (`random_page_cost=4`, `work_mem=4MB`). `bench.py` prewarms every relation with `pg_prewarm`, so every timed run reads from shared_buffers
- Defaults that differ between the two: 18 has `data_checksums=on` (initdb default since 18), `io_method=worker` and `effective_io_concurrency=16`; 17 has `data_checksums=off` and `effective_io_concurrency=0` (17's default on macOS, which lacks `posix_fadvise`). Checksums are checked when a page comes in from disk and asynchronous I/O only changes reads from disk, and no timed run read from disk
- Timing: the laptop was busy with other work the whole time (load average 15 to 35 from other processes, about 3 to 6 cores in use). `run.sh` first loaded each cluster and ran `bench.py` once; those timings were far noisier and were dropped. Then five rounds of `bench.py`, alternating 18 and 17, each starting when the other processes used under 5 cores (log below). `combine.py` pools the 7 timed runs of all five rounds, so every time is the median of 35 runs after 2 warm-up runs per round, from psql's `\timing`, including the local TCP round trip. Each query runs in one backend on one core. Plans and buffer counts were identical in every round
- Files: `01_setup-pgNN.out`, `02_skip_setup-pgNN.out`, `03_index_order-pgNN.out`, `rounds/bench-pgNN-r1..5.out/.json`, `bench-pgNN.json` (pooled)

```text
r1 pg18 14:00:21-14:01:07   r1 pg17 14:01:58-14:03:04
r2 pg18 14:03:15-14:03:50   r2 pg17 14:04:01-14:05:07
r3 pg18 14:05:08-14:05:41   r3 pg17 14:06:02-14:07:20
r4 pg18 14:07:28-14:08:02   r4 pg17 14:08:03-14:09:38
r5 pg18 14:09:39-14:10:14   r5 pg17 14:10:24-14:11:27
```

No cloud VM or remote server was used for this part: the differences here come from how many pages each plan reads, and those page counts are the same on any machine with the same data and settings. Parts 1 and 2 ran on PostgreSQL 17 on a cloud VM.

## The first run, 2026-11-13

`first-run-2026-11-13/` holds the first run on the same laptop, with PostgreSQL 17.7 and 18.6 from Homebrew, `shared_buffers=4GB`, four skip scan indexes instead of seven, and one bench run per version. It is kept for reference only; 18.6 has since been replaced by 18.7 and nothing in the article comes from it.
