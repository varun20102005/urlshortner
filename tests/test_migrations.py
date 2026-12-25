"""Exercise startup and upgrades in an isolated, rolled-back schema."""
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError


@pytest.fixture
def schema(test_db):
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    with test_db.get_bind().connect() as conn:
        name = "upgrade_" + uuid4().hex
        conn.execute(text(f"CREATE SCHEMA {name}"))
        conn.execute(text(f"SET LOCAL search_path TO {name}"))
        config.attributes["connection"] = conn
        yield conn, config
        # Connection close rolls back the isolated schema and all test data.


def test_adopt_backfill_and_upgrade_twice(schema):
    conn, config = schema
    command.upgrade(config, "0001")
    # Simulate an installation that predates Alembic.
    conn.execute(text("DROP TABLE alembic_version"))
    conn.execute(text("INSERT INTO users(email) VALUES ('history@example.org')"))
    conn.execute(text("""
        INSERT INTO urls(short_code, original_url, user_id, click_count)
        VALUES ('old', 'https://example.org/', 1, 3)
    """))
    conn.execute(text("""
        INSERT INTO click_events(url_id, clicked_at) VALUES
        (1, '2025-04-30 23:59:59'), (1, '2025-05-01 00:00:00'), (1, '2025-05-01 01:00:00')
    """))
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    assert conn.scalar(text("SELECT click_count FROM urls")) == 3
    totals = text("SELECT clicks FROM daily_clicks ORDER BY click_date")
    assert conn.scalars(totals).all() == [1, 2]

    command.downgrade(config, "0001")
    command.upgrade(config, "head")
    conn.execute(text("""
        INSERT INTO click_events(url_id, clicked_at)
        VALUES (1, '2025-05-01'), (1, '2025-05-02'), (1, '2025-05-01')
    """))
    assert conn.scalars(totals).all() == [1, 4, 1]
    conn.execute(text("DELETE FROM click_events"))
    assert conn.scalars(totals).all() == [1, 4, 1]
    with pytest.raises(DBAPIError, match="retained history"):
        command.downgrade(config, "0001")
