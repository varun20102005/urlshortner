"""Optional cached redirects and replay-safe PostgreSQL click ingestion."""
import json
import logging
import time
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from fastapi.responses import RedirectResponse
from redis.exceptions import RedisError, ResponseError
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError

from app.models import URL

log = logging.getLogger(__name__)
STREAM = "linkly:clicks:v1"
GROUP = "analytics"
BATCH = 250

PERSIST = text("""
    WITH events AS (
        SELECT DISTINCT ON (event_id) event_id, url_id, clicked_at
        FROM jsonb_to_recordset(CAST(:events AS jsonb))
            AS e(event_id uuid, url_id bigint, clicked_at timestamp)
    ), accepted AS (
        INSERT INTO stream_receipts(event_id, url_id)
        SELECT e.event_id, e.url_id FROM events e JOIN urls u ON u.id=e.url_id
        ORDER BY e.event_id
        ON CONFLICT DO NOTHING RETURNING event_id, url_id
    ), totals AS (
        SELECT url_id, count(*) AS clicks FROM accepted GROUP BY url_id
    ), updated AS (
        UPDATE urls SET click_count = click_count + totals.clicks
        FROM totals WHERE urls.id = totals.url_id RETURNING urls.id
    )
    INSERT INTO click_events(url_id, clicked_at)
    SELECT a.url_id, e.clicked_at FROM accepted a
    JOIN events e USING(event_id, url_id)
    JOIN updated u ON u.id=a.url_id
""")


def key(code):
    return "linkly:destination:v1:" + code


def invalidate(client, code):
    try:
        client.delete(key(code))
    except RedisError as exc:
        raise HTTPException(503, "Unable to invalidate redirect. Retry deletion.") from exc


def lookup(client, db, code):
    cached = client.get(key(code))
    if cached is not None:
        return json.loads(cached)

    # Serialize fills against the owner's FOR UPDATE deletion lock.
    with db.begin():
        link = db.scalar(select(URL).where(URL.short_code == code).with_for_update(read=True))
        if link is None or not link.enabled:
            raise HTTPException(404, "Short URL not found")
        expiry = link.expires_at.timestamp() if link.expires_at else None
        entry = [link.id, link.original_url, expiry]
        ttl = 60 if expiry is None else min(60, int(expiry - time.time()))
        if ttl > 0:
            client.set(key(code), json.dumps(entry), ex=ttl, nx=True)
        return entry


def persist(connection, events):
    connection.execute(PERSIST, {"events": json.dumps(events)})


def redirect(client, db, code, fallback):
    try:
        url_id, destination, expiry = lookup(client, db, code)
    except RedisError:
        log.warning("Cache unavailable, using synchronous redirect")
        return fallback(db, code)

    now = datetime.now(timezone.utc)
    if expiry is not None and expiry <= now.timestamp():
        raise HTTPException(410, "This short URL has expired")
    event = dict(event_id=str(uuid4()), url_id=str(url_id),
                 clicked_at=now.replace(tzinfo=None).isoformat())
    try:
        client.xadd(STREAM, event)
    except RedisError:
        # A timeout can happen after XADD succeeds. Reuse the event UUID.
        log.warning("Stream write uncertain, recording click in PostgreSQL")
        with db.begin():
            persist(db, [event])
    return RedirectResponse(destination, status_code=302)


def flush(client, engine, messages):
    if not messages:
        return
    ids, events = zip(*messages)
    with engine.begin() as connection:
        persist(connection, events)
    # A crash between commit and acknowledgment is safe to replay.
    with client.pipeline(transaction=True) as pipe:
        pipe.xack(STREAM, GROUP, *ids)
        pipe.xdel(STREAM, *ids)
        pipe.execute()


def run(client, engine):
    consumer = str(uuid4())
    cursor = "0-0"
    while True:
        try:
            try:
                client.xgroup_create(STREAM, GROUP, id="0-0", mkstream=True)
            except ResponseError as exc:
                if not str(exc).startswith("BUSYGROUP"):
                    raise
            while True:
                cursor, pending, *_ = client.xautoclaim(
                    STREAM, GROUP, consumer, 30000, cursor, count=BATCH
                )
                flush(client, engine, pending)
                for _, messages in client.xreadgroup(
                    GROUP, consumer, {STREAM: ">"}, count=BATCH, block=400
                ):
                    flush(client, engine, messages)
        except (RedisError, SQLAlchemyError):
            log.exception("Click worker retrying in two seconds")
            time.sleep(2)


if __name__ == "__main__":
    from app.cache import redis_client
    from app.database import engine
    run(redis_client, engine)
