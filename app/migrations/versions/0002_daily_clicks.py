"""Maintain UTC daily counts and support cursor paging and retention."""
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    # Take locks in redirect order, so older app instances cannot insert events
    # between the historical backfill and trigger installation.
    op.execute("LOCK TABLE urls, click_events IN SHARE ROW EXCLUSIVE MODE")
    op.execute("CREATE INDEX ix_urls_user_id_id ON urls(user_id, id)")
    op.execute("DROP INDEX IF EXISTS ix_urls_user_id")
    op.execute("CREATE INDEX ix_click_events_clicked_at_id ON click_events(clicked_at, id)")
    op.execute("""
        CREATE TABLE daily_clicks (
            url_id BIGINT NOT NULL REFERENCES urls(id) ON DELETE CASCADE,
            click_date DATE NOT NULL,
            clicks BIGINT NOT NULL,
            PRIMARY KEY (url_id, click_date)
        )
    """)
    # clicked_at is stored as a UTC timestamp without time zone.
    op.execute("""
        INSERT INTO daily_clicks (url_id, click_date, clicks)
        SELECT url_id, clicked_at::date, count(*)
        FROM click_events GROUP BY url_id, clicked_at::date
    """)
    op.execute("""
        CREATE FUNCTION record_daily_click() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO daily_clicks (url_id, click_date, clicks)
            SELECT url_id, clicked_at::date, count(*) FROM new_events
            GROUP BY url_id, clicked_at::date ORDER BY 1, 2
            ON CONFLICT (url_id, click_date) DO UPDATE
                SET clicks = daily_clicks.clicks + EXCLUDED.clicks;
            RETURN NULL;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER aggregate_click AFTER INSERT ON click_events
        REFERENCING NEW TABLE AS new_events
        FOR EACH STATEMENT EXECUTE FUNCTION record_daily_click()
    """)


def downgrade():
    # Removing daily counts after retention would silently lose history.
    op.execute("LOCK TABLE urls, click_events IN SHARE ROW EXCLUSIVE MODE")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT url_id, click_date, clicks FROM daily_clicks
                EXCEPT
                SELECT url_id, clicked_at::date, count(*)
                FROM click_events GROUP BY url_id, clicked_at::date
            ) THEN
                RAISE EXCEPTION 'Daily counts include retained history. Roll back the app only.';
            END IF;
        END;
        $$
    """)
    op.execute("DROP TRIGGER aggregate_click ON click_events")
    op.execute("DROP FUNCTION record_daily_click()")
    op.drop_table("daily_clicks")
    op.drop_index("ix_click_events_clicked_at_id", table_name="click_events")
    op.create_index("ix_urls_user_id", "urls", ["user_id"])
    op.drop_index("ix_urls_user_id_id", table_name="urls")
