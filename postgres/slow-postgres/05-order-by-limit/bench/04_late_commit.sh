#!/bin/sh
# Slow Postgres part 5: a sync job that reads forward with a keyset cursor misses a row whose transaction
# started before the last row it saw and committed after it. Usage: sh 04_late_commit.sh [container].
# Uses its own small table, order_events, and drops it at the end.
C=${1:-sp05-pg18}
q() { docker exec -i "$C" psql -U postgres -X -q -At -v ON_ERROR_STOP=1 -c "SET timezone = 'UTC'; $1"; }

q "DROP TABLE IF EXISTS order_events;
   CREATE TABLE order_events (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, order_id bigint NOT NULL,
                              created_at timestamptz NOT NULL DEFAULT now());
   CREATE INDEX ON order_events (created_at, id);
   INSERT INTO order_events (order_id) SELECT g FROM generate_series(1, 3) g;"
cur=$(q "SELECT created_at || '|' || id FROM order_events ORDER BY created_at DESC, id DESC LIMIT 1")
ts=${cur%|*}; id=${cur#*|}
echo "cursor after the first read: ($ts, $id)"

# session A: now() is fixed when its transaction starts, and it takes 3 seconds to commit
docker exec -i "$C" psql -U postgres -X -q -c "BEGIN; INSERT INTO order_events (order_id) VALUES (101); SELECT pg_sleep(3); COMMIT;" >/dev/null &
sleep 1
# session B starts a second later and commits at once
q "INSERT INTO order_events (order_id) VALUES (102)"

echo "poll 1, A still open:"
got=$(q "SELECT created_at || '|' || id FROM order_events WHERE (created_at, id) > ('$ts', $id) ORDER BY created_at, id")
echo "$got"
last=$(echo "$got" | tail -1); ts=${last%|*}; id=${last#*|}
wait
echo "poll 2, A committed, cursor ($ts, $id):"
q "SELECT count(*) || ' new rows' FROM order_events WHERE (created_at, id) > ('$ts', $id)"
echo "poll 2 with an id cursor instead, id > $id:"
q "SELECT count(*) || ' new rows' FROM order_events WHERE id > $id"
echo "the table:"
q "SELECT id, order_id, created_at FROM order_events ORDER BY id"
q "DROP TABLE order_events"
