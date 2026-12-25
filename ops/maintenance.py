"""Verified local PostgreSQL archives. Uses the standard libpq PG* environment."""
from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

PRUNE = """
WITH batch AS (
    SELECT e.id FROM click_events e
    WHERE e.clicked_at < (now() AT TIME ZONE 'UTC')::date - :days
      AND EXISTS (SELECT 1 FROM daily_clicks d
                  WHERE d.url_id=e.url_id AND d.click_date=e.clicked_at::date)
    ORDER BY e.clicked_at, e.id LIMIT 5000
), removed AS (
    DELETE FROM click_events e USING batch WHERE e.id=batch.id RETURNING e.id
)
SELECT count(*) FROM removed;
"""


def restore_check(archive, run=subprocess.run):
    """Only drop the fresh database successfully created by this drill."""
    import secrets
    target = "linkly_verify_" + secrets.token_hex(12)
    run(["createdb", "-w", "-T", "template0", target], check=True)
    try:
        run(["pg_restore", "-w", "--single-transaction", "--no-owner",
             "-d", target, str(archive)], check=True)
        check = """
        SELECT version_num = '0004' AND EXISTS (
            SELECT 1 FROM pg_trigger WHERE tgrelid='click_events'::regclass
            AND tgname='aggregate_click' AND tgenabled IN ('O','A')
        ) AND NOT EXISTS (
            SELECT 1 FROM daily_clicks d LEFT JOIN urls u ON u.id=d.url_id
            WHERE u.id IS NULL OR d.clicks < 0
        ) AND to_regclass('pending_clicks') IS NOT NULL
          AND to_regclass('stream_receipts') IS NOT NULL FROM alembic_version
        """
        result = run(["psql", "-X", "-w", "-qAt", "-d", target, "-v", "ON_ERROR_STOP=1",
                      "-c", check], check=True, text=True, capture_output=True)
        if result.stdout.strip() != "t":
            raise RuntimeError("Restored schema or counts failed validation")
    finally:
        run(["dropdb", "-w", target], check=True)


def maintain(folder, days=0, run=subprocess.run, verify=False):
    if days != 0 and not 30 <= days <= 365000:
        raise ValueError("Retention must be disabled (0) or 30–365000 days")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder, prefix=".pending-", delete=False) as tmp:
        pending = Path(tmp.name)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    archive = folder / f"vkurl-{stamp}-{pending.name[9:]}.dump"
    try:
        run(["pg_dump", "-w", "-Fc", "-f", str(pending)], check=True)
        if pending.stat().st_size == 0:
            raise ValueError("Empty backup")
        run(["pg_restore", "--exit-on-error", "-f", os.devnull, str(pending)], check=True)
        if verify or days:
            restore_check(pending, run)
        pending.replace(archive)
    finally:
        pending.unlink(missing_ok=True)
    print(f"Saved {archive.name}", flush=True)
    cutoff = time.time() - 14 * 86400
    for old in folder.glob("vkurl-????????T??????Z-????????.dump"):
        if old != archive and not old.is_symlink() and old.is_file() and old.stat().st_mtime < cutoff:
            old.unlink()
    if days:
        while True:
            result = run(["psql", "-X", "-w", "-qAt", "-v", "ON_ERROR_STOP=1",
                          "-v", f"days={days}"], check=True, input=PRUNE, text=True, capture_output=True)
            if int(result.stdout.strip()) < 5000:
                break
    return archive


def main():
    mode = sys.argv[1:] or ["once"]
    if mode not in (["once"], ["daily"]):
        raise SystemExit("Use once or daily")
    if not os.environ.get("PGDATABASE") or not os.environ.get("BACKUP_DIR"):
        raise SystemExit("Set PGDATABASE and BACKUP_DIR")
    os.umask(0o077)
    while True:
        maintain(Path(os.environ["BACKUP_DIR"]), int(os.getenv("RAW_CLICK_RETENTION_DAYS", "0")), verify=os.getenv("VERIFY_RESTORE") == "1")
        if mode == ["once"]:
            return
        time.sleep(86400)


if __name__ == "__main__":
    main()
