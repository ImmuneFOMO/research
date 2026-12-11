#!/bin/sh
# The whole lab on one PostgreSQL major version in a fresh container: sh run.sh 19 (or 18, 17).
# Writes 01_setup-pg<V>.out, bench-pg<V>.out/.json, 03_pagination-pg<V>.out, 04_late_commit-pg<V>.out and
# 05_nulls_last-pg<V>.out here, then removes the container and its volume. About 5 minutes.
set -eu
V=${1:-19}
C=sp05-pg$V
cd "$(dirname "$0")"
docker rm -fv "$C" >/dev/null 2>&1 || true
docker run -d --name "$C" --shm-size=1g -e POSTGRES_HOST_AUTH_METHOD=trust "postgres:$V" \
  -c shared_buffers=1GB -c jit=off -c max_parallel_workers_per_gather=0 >/dev/null
# the entrypoint runs a temporary server for initdb first, so wait for the real one
until docker logs "$C" 2>&1 | grep -q 'init process complete'; do sleep 1; done
until docker exec "$C" pg_isready -U postgres -q; do sleep 1; done
p() { docker exec -i "$C" psql -U postgres -X -v ON_ERROR_STOP=1; }
p < 01_setup.sql > "01_setup-pg$V.out" 2>&1
OUT="bench-pg$V" PYTHONDONTWRITEBYTECODE=1 python3 bench.py "$C" > /dev/null
p < 03_pagination.sql > "03_pagination-pg$V.out" 2>&1
sh 04_late_commit.sh "$C" > "04_late_commit-pg$V.out" 2>&1
p < 05_nulls_last.sql > "05_nulls_last-pg$V.out" 2>&1
docker rm -fv "$C" >/dev/null
echo "done: PostgreSQL $V"
