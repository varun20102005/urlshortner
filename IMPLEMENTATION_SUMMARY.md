# vkurl implementation notes

[Setup and API guide](readme.md) | [Database migrations](app/migrations/versions) | [Live integration test](tests/check_live_streams.py)

## A redirect from request to report

A public GET returns a 302 with the destination in Location. Unknown and paused codes return 404. Expired links return 410. The dashboard can change or delete an owned link, so a cached destination must be invalidated on edit, pause, resume and deletion.

| Mode | Request work | Worker | Main trade-off |
| --- | --- | --- | --- |
| sync | Guarded UPDATE and event insert in one PostgreSQL transaction | None | A popular link can serialize updates on one row. |
| batch | Validate and enqueue a pending row in PostgreSQL | python -m app.click_worker | The queue survives a worker restart. Every request still uses PostgreSQL. |
| streams | Read the cache, fetch a missing destination from PostgreSQL and enqueue an event with a UUID | python -m app.streams | Warm hits avoid PostgreSQL. Reports lag and Redis durability matters. |

Use one mode across all API replicas. Keep sync for immediate reporting. For native installations set CLICK_MODE on the API and start the matching worker with the same database and Redis settings. A worker must remain running for either asynchronous mode.

## Consistency and recovery

- The database trigger aggregates inserted events by link and UTC date. It handles a batch in one statement. Dashboard queries and CSV exports read daily totals even after older raw events are pruned.
- Batch workers claim pending rows with SKIP LOCKED. Removal and counter updates commit together. A rollback leaves those events available.
- Streams caches a destination for at most 60 seconds, bounded by link expiry. A shared lock during a cache fill coordinates with the exclusive lock used by edits and deletion. A Redis invalidation failure rejects the change with 503. Requests already in flight can complete.
- Redis lookup failures fall back to the synchronous path. If enqueue confirmation is lost, PostgreSQL records the same UUID. The worker accepts a UUID only once and acknowledges messages after the database commits. A worker can reclaim messages idle for 30 seconds. Deleting a link removes its receipts and late events for that ID are ignored.
- Receipts grow by one row per accepted stream event until the link is deleted. Raw retention does not remove receipts. Monitor database size, worker logs and queue depth. A growing queue increases reporting delay.
- Compose uses Redis AOF with one-second fsync and no eviction. A crash can lose recent events. A PostgreSQL backup excludes unprocessed Redis events. Use a dedicated Redis instance for streams. The hosted allkeys-lru configuration is unsuitable for a durable queue.

## Operating the queues

Run these commands in the Compose project directory. The first checks batch backlog and the second checks stream length.

~~~sh
docker compose exec -T db psql -U postgres -d linkly -c "SELECT count(*) FROM pending_clicks"
docker compose exec -T redis redis-cli XLEN linkly:clicks:v1
docker compose --profile streams logs --tail 50 stream-worker
~~~

Before switching modes or restoring a snapshot, stop incoming requests, let the active queue drain to zero, stop its worker and wait at least 60 seconds for cache entries to expire. Use fresh Redis state after a restore. Avoid trimming the stream while messages are pending.

## Validation

1. Use a disposable PostgreSQL database named url_shortener_test. Set TEST_DATABASE_URL, install requirements-dev.txt and run python -m pytest -q. The fixtures delete test rows between cases. Google identities are simulated and Redis uses an in-memory test double.
2. With Docker running, use python tests/check_live_streams.py. The isolated project verifies cache fill, 20 warm redirects with database checkout forbidden, and 22 delivered messages representing 21 distinct events. The worker must empty the stream and all four database counts must equal 21.
3. Run python e2e/browser.py against a local test stack with Chromium installed. It exercises the dashboard with a temporary account.
4. For a benchmark, record the mode, worker count, hardware, request count, median and p95. A short in-process test does not establish production throughput or tail latency.

For the backup schedule, retention policy and manual restore commands see [database recovery](readme.md#database-upgrades-and-recovery). A local restore drill cannot protect against loss of the entire host. Store separate encrypted copies and rehearse recovery on a clean system.
