# Machines

Everything in this folder ran on one machine. Settings: `shared_buffers=1GB`, `jit=off`, `max_parallel_workers_per_gather=0` (the same as part 2), plus `log_autovacuum_min_duration=0` so the server log shows every autovacuum run. Every autovacuum setting is at its default: `autovacuum_naptime=1min`, `autovacuum_analyze_threshold=50`, `autovacuum_analyze_scale_factor=0.1`, `default_statistics_target=100`. The first lines of each `01_setup-pg*.out` list the settings as the server reported them.

## instabox `offload`

- Cloud VM (Firecracker on KVM), 4 vCPU AMD EPYC, 7.8 GiB RAM, no swap
- Debian GNU/Linux 13 (trixie), kernel 6.18.60-instabox, clocksource `tsc`, Docker 29.8.2
- PostgreSQL 18.7 (Debian 18.7-1.pgdg13+2), Docker image `postgres:18`, `postgres@sha256:2ea8630df176ad090ec92136dee850397c5af8781e4bcf2e4162593691c61bbc`. Defaults that differ from 17: `data_checksums=on` (initdb default since 18), `io_method=worker`, `effective_io_concurrency=16`
- PostgreSQL 17.12 (Debian 17.12-1.pgdg13+1), Docker image `postgres:17`, `postgres@sha256:0d938e975177bef9f1f61f3f9dbcf2e0aa0a139568f66d3415ed8892eb97f6ac`. `data_checksums=off`, `effective_io_concurrency=1`
- 2026-11-17, 13:24 to 13:59 UTC, one VM session: scripts 01 to 06 on 18 in a fresh container (`sp03-pg18`), then the same on 17 (`sp03-pg17`), then `07_frozen_insert.sql` on 18 and on 17, one after the other, each in its own fresh container after `01_setup.sql`. `run.sh` does all of this for one version. The only other container on the VM was an idle Bugsink; load average stayed under 1.1
- Files: `*-pg18.out`, `timeline-pg18.*`, `autovacuum-pg18.log`, `autovacuum-07-pg18.log` and the same with `-pg17`

The table is 418 MB with 197 MB of indexes after `01_setup.sql`. It fits in `shared_buffers`, so every timing is warm: no reads from disk, and PostgreSQL 18's asynchronous I/O has nothing to do.

## The first run, PostgreSQL 17.12, 2026-11-13

`pg17-2026-11-13/` holds the first run, on the same VM with the `postgres:17` image of that week (`postgres@sha256:846a7ddaa67a4b354ae1d21087b683901aa6113a4ed626d3787cfbf6c85e3e07`, also 17.12). The scripts then didn't print the settings, the insert threshold or section 8 of `04_bulk_load.sql`. The data is the same; ANALYZE samples at random, so the estimates differ a little.
