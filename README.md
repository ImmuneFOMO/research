# research

The benchmarks behind my articles. Each folder has the code, the setup and the raw output, so you can check my numbers or run them on your own hardware.

## Postgres

**Slow Postgres**, a series on why a query gets slow and what to check first.

1. [Postgres not using your index? It's counting pages, not rows](https://hackernoon.com/postgres-not-using-your-index-its-counting-pages-not-rows) ([code](postgres/slow-postgres/01-index-vs-seq-scan))
2. [Reading Postgres EXPLAIN ANALYZE when the planner expects 300 rows and gets 15,000](https://hackernoon.com/reading-postgres-explain-analyze-when-the-planner-expects-300-rows-and-gets-15000) ([code](postgres/slow-postgres/02-reading-explain-analyze))
3. [How Stale PostgreSQL Statistics Made a Query 580 Times Slower](https://hackernoon.com/how-stale-postgresql-statistics-made-a-query-580-times-slower) ([code](postgres/slow-postgres/03-stale-statistics))
4. [Postgres 18 skip scan turns 393 ms into 2.4 ms for one column order only](https://hackernoon.com/postgres-18-skip-scan-turns-393-ms-into-24-ms-for-one-column-order-only) ([code](postgres/slow-postgres/04-composite-index-order))

More parts are on the way.

## LLMs

- [What's the Best Decision Model? I Benchmarked 17 Against GPT-6.1 and Claude](https://medium.com/@Anatolii_Zhadan/whats-the-best-decision-model-i-benchmarked-17-against-gpt-6-1-and-claude-9f723186daed) ([code](llm/decision-models))

All my articles are on [fomo.moe](https://fomo.moe).
