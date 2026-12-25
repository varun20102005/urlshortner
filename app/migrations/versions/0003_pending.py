"""Add a durable optional queue without rewriting existing events."""
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade():
    op.execute("""
        CREATE TABLE pending_clicks (
            id BIGSERIAL PRIMARY KEY,
            url_id BIGINT NOT NULL REFERENCES urls(id) ON DELETE CASCADE,
            clicked_at TIMESTAMP NOT NULL
        )
    """)
    op.execute("CREATE INDEX ix_pending_clicks_url_id ON pending_clicks(url_id)")


def downgrade():
    op.execute("LOCK TABLE pending_clicks IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pending_clicks) THEN
                RAISE EXCEPTION 'Drain pending clicks before downgrade';
            END IF;
        END $$;
    """)
    op.drop_table("pending_clicks")
