"""Create the v2 schema or adopt the existing unversioned tables."""
from alembic import op

revision = "0001"
down_revision = None


def upgrade():
    # Freeze the baseline independently of future ORM changes.
    op.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id BIGSERIAL PRIMARY KEY,
            email VARCHAR(255) NOT NULL,
            google_sub VARCHAR(255),
            hashed_password VARCHAR(255),
            created_at TIMESTAMP NOT NULL DEFAULT now()
        )
    """)
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS google_sub VARCHAR(255)")
    op.execute("ALTER TABLE users ALTER COLUMN hashed_password DROP NOT NULL")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users(email)")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_users_google_sub ON users(google_sub)")
    op.execute("""
        CREATE TABLE IF NOT EXISTS urls (
            id BIGSERIAL PRIMARY KEY,
            short_code VARCHAR(20) NOT NULL UNIQUE,
            original_url TEXT NOT NULL,
            created_at TIMESTAMP NOT NULL DEFAULT now(),
            enabled BOOLEAN NOT NULL DEFAULT true,
            click_count BIGINT NOT NULL,
            expires_at TIMESTAMPTZ,
            user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE
        )
    """)
    op.execute("ALTER TABLE urls ADD COLUMN IF NOT EXISTS enabled BOOLEAN NOT NULL DEFAULT true")
    op.execute("CREATE INDEX IF NOT EXISTS ix_urls_user_id ON urls(user_id)")
    op.execute("""
        CREATE TABLE IF NOT EXISTS click_events (
            id BIGSERIAL PRIMARY KEY,
            url_id BIGINT NOT NULL REFERENCES urls(id) ON DELETE CASCADE,
            clicked_at TIMESTAMP NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_click_events_url_id_clicked_at
        ON click_events(url_id, clicked_at)
    """)


def downgrade():
    raise RuntimeError("The baseline may contain pre-existing user data. Restore a backup instead.")
