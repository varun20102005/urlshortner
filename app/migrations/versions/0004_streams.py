"""Deduplicate retried stream clicks, including ambiguous producer timeouts."""
from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade():
    op.execute("""
        CREATE TABLE stream_receipts (
            event_id UUID PRIMARY KEY,
            url_id BIGINT NOT NULL REFERENCES urls(id) ON DELETE CASCADE
        )
    """)
    op.execute("CREATE INDEX ix_stream_receipts_url_id ON stream_receipts(url_id)")


def downgrade():
    op.drop_table("stream_receipts")
