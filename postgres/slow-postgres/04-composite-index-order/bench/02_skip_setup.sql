-- Extra indexes for the skip scan test: the same (x, created_at) shape with 100 to 200,000 distinct values in x.
-- All of them plus the table and the first four indexes come to about 3.7 GB, so shared_buffers needs 5GB to hold everything.
-- customer_id runs from 1 to 200,000, so customer_id % N has exactly N values.
\timing on
CREATE INDEX orders_c100_created_idx   ON orders ((customer_id % 100), created_at);
CREATE INDEX orders_c1000_created_idx  ON orders ((customer_id % 1000), created_at);
CREATE INDEX orders_c10000_created_idx ON orders ((customer_id % 10000), created_at);
CREATE INDEX orders_c20000_created_idx ON orders ((customer_id % 20000), created_at);
CREATE INDEX orders_c50000_created_idx ON orders ((customer_id % 50000), created_at);
CREATE INDEX orders_c100000_created_idx ON orders ((customer_id % 100000), created_at);
CREATE INDEX orders_customer_created_idx ON orders (customer_id, created_at);
ANALYZE orders;
SELECT relname, pg_size_pretty(pg_relation_size(oid)) AS size, pg_relation_size(oid) AS bytes
FROM pg_class WHERE relname LIKE 'orders_c%created_idx' ORDER BY relname;
-- what the planner believes about the first column of each index: n_distinct drives the skip scan cost estimate
SELECT tablename, attname, n_distinct FROM pg_stats
WHERE (tablename = 'orders' AND attname IN ('status', 'customer_id', 'created_at')) OR tablename LIKE 'orders_c%created_idx'
ORDER BY n_distinct;
