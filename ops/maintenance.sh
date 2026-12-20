#!/bin/sh
# Run against one database using libpq's PG* environment variables.
set -eu
umask 077
: "${PGDATABASE:?Set PGDATABASE to the source database}"
: "${BACKUP_DIR:?Mount a persistent directory and set BACKUP_DIR}"
days=${RAW_CLICK_RETENTION_DAYS:-0}
case "$days" in
    ''|*[!0-9]*) echo "Invalid RAW_CLICK_RETENTION_DAYS" >&2; exit 2 ;;
esac
if ! [ "$days" -eq 0 ] && ! [ "$days" -ge 30 ]; then
    echo "Set RAW_CLICK_RETENTION_DAYS to 0 (disabled) or at least 30" >&2
    exit 2
fi
mkdir -p "$BACKUP_DIR"
cd "$BACKUP_DIR"

run_maintenance() {
    tmp=$(mktemp .vkurl-XXXXXXXX)
    trap 'rm -f "$tmp"' EXIT
    archive="vkurl-$(date -u +%Y%m%dT%H%M%SZ)-${tmp#.vkurl-}.dump"
    pg_dump --no-password --format=custom --file="$tmp"
    # Read the complete archive, including data blocks, before publishing it.
    pg_restore --exit-on-error --file=/dev/null "$tmp"
    mv "$tmp" "$archive"
    trap - EXIT
    echo "Saved $archive"
    find . -maxdepth 1 -type f -name 'vkurl-????????T??????Z-????????.dump' -mtime +13 -delete

    if [ "$days" -eq 0 ]; then return; fi
    # Advance in small transactions. Only prune events with a daily summary.
    while :; do
        deleted=$(psql -X -w -qAt -v ON_ERROR_STOP=1 -v days="$days" <<'SQL'
WITH batch AS (
    SELECT e.id
    FROM click_events e
    WHERE e.clicked_at < (now() AT TIME ZONE 'UTC')::date - :days
      AND EXISTS (
          SELECT 1 FROM daily_clicks d
          WHERE d.url_id = e.url_id AND d.click_date = e.clicked_at::date
      )
    ORDER BY e.clicked_at, e.id
    LIMIT 5000
), removed AS (
    DELETE FROM click_events e USING batch WHERE e.id = batch.id RETURNING e.id
)
SELECT count(*) FROM removed;
SQL
        )
        echo "Pruned $deleted raw events"
        [ "$deleted" -eq 5000 ] || break
    done
}

case "${1:-once}" in
    once) run_maintenance ;;
    daily) while :; do run_maintenance; sleep 86400; done ;;
    *) echo "Usage: maintenance.sh [once|daily]" >&2; exit 2 ;;
esac
