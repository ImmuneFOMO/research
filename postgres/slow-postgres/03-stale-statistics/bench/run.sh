#!/bin/sh
# The whole lab on one PostgreSQL major version, in fresh containers: sh run.sh 18 (or 17).
# Scripts 01 to 06 share one container; 07 needs a fresh 01_setup, so it gets a second one.
# `sh run.sh 18 07` runs only that second part. Writes <script>-pg<V>.out, timeline-pg<V>.out/.json and
# autovacuum[-07]-pg<V>.log here, then removes the containers and their volumes. About 20 minutes.
set -eu
V=${1:-18}
cd "$(dirname "$0")"

start() {
  C=$1
  docker rm -fv "$C" >/dev/null 2>&1 || true
  docker run -d --name "$C" --shm-size=1g -e POSTGRES_HOST_AUTH_METHOD=trust "postgres:$V" \
    -c shared_buffers=1GB -c jit=off -c max_parallel_workers_per_gather=0 -c log_autovacuum_min_duration=0 >/dev/null
  # the entrypoint runs a temporary server for initdb first, so wait for the real one
  until docker logs "$C" 2>&1 | grep -q 'init process complete'; do sleep 1; done
  until docker exec "$C" pg_isready -U postgres -q; do sleep 1; done
}
run() { docker exec -i "$C" psql -U postgres < "$1.sql" > "$1-pg$V.out" 2>&1; }
stop() {
  docker logs "$C" 2>&1 | awk '/LOG:  automatic (vacuum|analyze)/ { p = 1; print; next } /^\t/ { if (p) print; next } { p = 0 }' > "$1"
  docker rm -fv "$C" >/dev/null
}

if [ "${2:-all}" = all ]; then
  start "sp03-pg$V"
  run 01_setup
  run 02_estimates
  OUT=timeline-pg$V python3 03_timeline.py "$C"
  run 04_bulk_load
  run 05_extended
  run 06_scale_factor
  stop "autovacuum-pg$V.log"
fi

start "sp03-pg$V-frozen"
docker exec -i "$C" psql -U postgres < 01_setup.sql > /dev/null 2>&1
run 07_frozen_insert
stop "autovacuum-07-pg$V.log"
