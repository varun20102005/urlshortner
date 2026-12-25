"""Serialize PostgreSQL upgrades across concurrently starting containers."""
from alembic import context
from sqlalchemy import text

from app import models  # Register all tables on Base.metadata.
from app.database import Base, engine


def migrate(connection):
    connection.execute(text("SET LOCAL lock_timeout = '5s'"))
    connection.execute(text("SELECT pg_advisory_xact_lock(2385611)"))
    context.configure(connection=connection, target_metadata=Base.metadata)
    context.run_migrations()


existing = context.config.attributes.get("connection")
if existing is None:
    with engine.begin() as connection:
        migrate(connection)
else:
    migrate(existing)
