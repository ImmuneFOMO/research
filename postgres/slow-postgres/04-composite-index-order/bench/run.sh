#!/bin/sh
# One full run on a throwaway cluster: ./run.sh <postgres bin dir> <port> <data dir>
# e.g. ./run.sh /opt/homebrew/opt/postgresql@18/bin 5504 /tmp/pglab4-18
# Writes 01_setup-pgNN.out, 02_skip_setup-pgNN.out, 03_index_order-pgNN.out, then ROUNDS (default 3) bench.py rounds
# into rounds/bench-pgNN-rK.out/.json, pools them into bench-pgNN.json with combine.py and stops the cluster.
set -e
BIN=$1 PORT=$2 DATA=$3
V=$("$BIN/postgres" --version | sed -E 's/.* ([0-9]+)\..*/\1/')
"$BIN/initdb" -D "$DATA" -U postgres -A trust -E UTF8 --locale=en_US.UTF-8 >/dev/null
cat >> "$DATA/postgresql.conf" <<CONF
port = $PORT
listen_addresses = '127.0.0.1'
shared_buffers = 5GB
jit = off
max_parallel_workers_per_gather = 0
max_wal_size = 8GB
CONF
"$BIN/pg_ctl" -D "$DATA" -l "$DATA.log" -w start
P="$BIN/psql -X -h 127.0.0.1 -p $PORT -U postgres"
$P -f 01_setup.sql > 01_setup-pg$V.out 2>&1
$P -f 02_skip_setup.sql > 02_skip_setup-pg$V.out 2>&1
$P -f 03_index_order.sql > 03_index_order-pg$V.out 2>&1
mkdir -p rounds
for r in $(seq 1 ${ROUNDS:-3}); do PSQL="$P" OUT=rounds/bench-pg$V-r$r PYTHONDONTWRITEBYTECODE=1 python3 bench.py >/dev/null; done
python3 combine.py $V
"$BIN/pg_ctl" -D "$DATA" -w stop
