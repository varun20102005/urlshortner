"""Optional durable click queue. Use python -m app.click_worker to drain it."""
import logging
import time
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from app.database import engine

ENQUEUE = text("""
    WITH target AS (
        SELECT id, original_url FROM urls
        WHERE short_code = :code AND enabled
          AND (expires_at IS NULL OR expires_at > clock_timestamp())
        FOR SHARE
    ), queued AS (
        INSERT INTO pending_clicks(url_id, clicked_at)
        SELECT id, clock_timestamp() AT TIME ZONE 'UTC' FROM target
    )
    SELECT original_url FROM target
""")

# Claim, count, and record events atomically. Rollback restores pending events.
DRAIN = text("""
    WITH batch AS (
        SELECT id FROM pending_clicks ORDER BY id LIMIT :size
        FOR UPDATE SKIP LOCKED
    ), claimed AS (
        DELETE FROM pending_clicks p USING batch b WHERE p.id=b.id
        RETURNING p.url_id, p.clicked_at
    ), totals AS (
        SELECT url_id, count(*) AS clicks FROM claimed GROUP BY url_id
    ), updated AS (
        UPDATE urls u SET click_count=u.click_count+t.clicks
        FROM totals t WHERE u.id=t.url_id RETURNING u.id
    )
    INSERT INTO click_events(url_id, clicked_at)
    SELECT c.url_id, c.clicked_at FROM claimed c JOIN updated u ON c.url_id=u.id
""")


def drain():
    with engine.begin() as connection:
        return connection.execute(DRAIN, {"size": 500}).rowcount


if __name__ == "__main__":
    while True:
        try:
            if drain() < 500:
                time.sleep(1)
        except SQLAlchemyError:
            logging.exception("Click batch rolled back")
            time.sleep(3)
