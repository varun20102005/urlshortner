# vkurl

[![Build and browser tests](https://github.com/varun20102005/urlshortner/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/varun20102005/urlshortner/actions/workflows/test.yml)

[Open vkurl](https://vkurl.onrender.com) Â· [Dashboard](https://vkurl.onrender.com/dashboard) Â· [API explorer](https://vkurl.onrender.com/docs) Â· [Service health](https://vkurl.onrender.com/health)

Shorten a URL, share it as a link or QR code, and track daily clicks. Each account has its own workspace. Anyone with an active short link can follow it without signing in.

![Desktop dashboard with a short link, click trend and management controls](docs/images/desktop.png)

## Redirect modes

| CLICK_MODE | Redirect path | When analytics update |
| --- | --- | --- |
| sync (default) | One PostgreSQL statement checks the link and records the click | Before the redirect |
| batch | PostgreSQL validates the link and stores a pending click | After the database worker commits |
| streams | Redis serves cached destinations and queues events. Misses query PostgreSQL. | After the stream worker commits |

Start with sync for immediate counts. For batch or streams, set `CLICK_MODE` in the Compose `.env` file and start the matching worker with `docker compose --profile batch up --build --wait` or `docker compose --profile streams up --build --wait`. The profile starts the worker. The variable selects the API behavior. Both are required.

See [implementation notes](IMPLEMENTATION_SUMMARY.md) for failure handling, recovery steps, test coverage and limitations.

## Using vkurl

1. Choose **Continue with Google** or register with an email address and password. If the same email already has a password account, enter your existing **vkurl password** to link Google.
2. Paste an HTTP or HTTPS destination. Leave the alias blank for a random ten-character Base62 code or choose 3â€“20 letters, digits, underscores or hyphens starting with a letter or digit. Optionally set a future expiry.
3. Copy the link or download an SVG from **QR codes**. Editing the destination keeps the printed code useful. Pause and resume a link, or delete it permanently.
4. Search by destination or code, filter by active, paused or expired status, and page through results. Refresh the dashboard to see counts and seven-day trends.
5. Open **Analytics** for daily clicks over 7, 14 or 30 days. CSV export includes all matching links across pages, with zero-click days included. Dates use UTC. Counts measure redirects, so repeated visits count separately.

## Screenshots

Captured on the live site with a temporary test account. The sample link was deleted after testing.

| Sign in | Mobile links |
| --- | --- |
| <img src="docs/images/login.png" alt="Google and email login" width="600"> | <img src="docs/images/mobile.png" alt="Mobile link controls" width="240"> |

![Daily click report for a test link](docs/images/analytics.png)

## Run locally

Install Docker with Compose and Python. Run these commands from the directory where you want the new checkout.

```sh
git clone https://github.com/varun20102005/urlshortner.git
cd urlshortner
python -c "import secrets; print('JWT_SECRET_KEY='+secrets.token_hex(32)); print('POSTGRES_PASSWORD='+secrets.token_hex(24))" > .env
docker compose up --build --wait
```

Open [localhost:8000/dashboard](http://localhost:8000/dashboard). Compose starts PostgreSQL 17, Redis 7, FastAPI and a daily backup service. The container applies migrations before starting Uvicorn. Run `docker compose down` to stop the stack while preserving the database volume. Keep `.env` private and reuse its values on restarts.

### Configuration

| Variable | Purpose |
| --- | --- |
| `JWT_SECRET_KEY` | Private random signing key shared by API instances |
| `POSTGRES_PASSWORD` | Local Compose database password, use random hex |
| `DATABASE_URL` | PostgreSQL connection for the API, supplied by Compose or the host |
| `REDIS_URL` | Redis connection for rate limiting and optional Streams processing |
| `RAW_CLICK_RETENTION_DAYS` | Maintenance only. Default `0` keeps all raw events. Use `90` for a 90-day window. |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | Access token lifetime, defaults to 30 minutes |
| `GOOGLE_CLIENT_ID` | Optional public web client ID for a custom origin |

For development without Docker, use Python 3.12, install `pip install -r requirements.txt`, and set `DATABASE_URL`, `REDIS_URL` and `JWT_SECRET_KEY` in the process environment. Run `python -m app.migrate` followed by `uvicorn app.main:app --reload`.

### Google and email authentication

The hosted dashboard uses Google Identity Services. For another deployment, create a Web application client in Google Auth Platform, register the exact JavaScript origin (for example `http://localhost:8000`), and set `GOOGLE_CLIENT_ID` for the API. With Compose, add it to `.env` and recreate the API container. No Google client secret is needed. The built-in public ID is offered only on the vkurl Render hostname.

The API verifies the Google ID token, audience, verified email and browser nonce. It associates accounts by Google subject. Email registration and login validate address syntax in the browser and API. Password registration does not verify mailbox ownership. Passwords are hashed with Argon2. The dashboard keeps the session JWT in local storage and removes it on logout.

The dashboard uses an HttpOnly, SameSite=Strict cookie scoped to `/api`. Use HTTPS outside localhost. Email and Google dashboard sign-in use `POST /api/auth/session` and `POST /api/auth/google/session`. Cookie requests require `X-Linkly-Dashboard: 1`. Sign out with `DELETE /api/auth/session`. Bearer clients can continue using the existing token endpoints.

## API guide

Use the interactive [OpenAPI documentation](https://vkurl.onrender.com/docs) for schemas. Send `Authorization: Bearer <token>` for account and link management.

| Method and path | Result |
| --- | --- |
| `POST /api/auth/register`, `POST /api/auth/login` | Email account creation and sign-in |
| `GET /api/auth/google/config`, `POST /api/auth/google` | Start Google sign-in and exchange the credential |
| `GET /api/auth/me` | Current account |
| `POST /api/shorten`, `GET /api/urls` | Create and list links |
| `GET`, `PATCH`, `DELETE /api/urls/{code}` | Inspect, edit, pause, resume or remove a link |
| `GET /api/urls/{code}/qr` | SVG QR code |
| `GET /api/analytics/{code}`, `GET /api/analytics/{code}/advanced` | Click summaries and time series |
| `GET /api/export.csv` | Filter by `q`, `state` and `days` |
| `GET /{code}` | Public 302 redirect, 404 for missing or paused links, 410 for expired links |
| `GET /health` | API, database and Redis checks |

For pagination, request `GET /api/urls?limit=10`. Pass the `X-Next-Cursor` response header unchanged as `cursor` on the next page. Stop when the header is absent. Restart from the first page if the account, search or filter changes. Counts describe the whole filtered set. Existing clients can still use `offset` separately.

## Database upgrades and recovery

Run `python -m app.migrate` or `python -m alembic upgrade head` with the target `DATABASE_URL`. Compose runs this on API startup. Revision 0001 creates or adopts the existing v2 schema. Revision 0002 backfills daily totals from stored UTC events, creates paging and cleanup indexes and installs the click trigger. Revision 0003 adds pending clicks and 0004 adds stream receipts. The initial backfill holds write locks on links and events. **Take a backup before upgrading an existing database and schedule the first rollout during low traffic.** The Compose backup service starts after the API is healthy.

Check the applied revision with `python -m alembic current`. To roll back application code, leave the expanded schema in place. Downgrading to 0001 is blocked if raw events no longer reconstruct the daily totals.

### Backups and retention

Compose runs [maintenance.py](ops/maintenance.py) on startup and every 24 hours. It writes a private PostgreSQL custom archive to the separate `backups` volume, reads it through `pg_restore` and verifies a restore in a temporary database before rotating matching archives after 14 days. The Compose drill requires permission to create and drop its own temporary database. A failed dump or archive check stops the job before rotation and pruning. Check `docker compose logs maintenance` for errors. Keep encrypted off-host copies for disaster recovery. Deleting Compose volumes also deletes the local backups.

Set `RAW_CLICK_RETENTION_DAYS=90` in `.env` and recreate the maintenance service to prune raw events older than the UTC cutoff after successful backups. Values below 30 days are rejected except for `0`, which disables pruning. The job deletes up to 5,000 rows per transaction, preserves the cutoff day and keeps daily and lifetime totals. Deleting a link still removes its analytics. Archives can contain data that has since been pruned.

On a hosted database, schedule `VERIFY_RESTORE=1 python3 ops/maintenance.py once` daily on a private worker with a persistent `BACKUP_DIR`, matching PostgreSQL client tools and libpq environment variables (`PGHOST`, `PGPORT`, `PGUSER`, `PGDATABASE`, `PGSSLMODE` and credentials). Use a dedicated backup directory per database. The Render web services do not run Compose jobs.

For a restore drill with local Compose, use a **new, empty** database and a trusted archive. The example creates `restore_check` and leaves the source database untouched.

```sh
docker compose exec -T maintenance python3 /maintenance.py once
docker compose exec -T db createdb -U postgres restore_check &&
docker compose exec -T maintenance sh -ec '
  latest=$(ls -t /backups/vkurl-*.dump | head -1)
  pg_restore --single-transaction --no-owner --no-acl -d restore_check "$latest"
  psql -X -d restore_check -c "SELECT version_num FROM alembic_version"
  psql -X -d restore_check -c "SELECT count(*), sum(clicks) FROM daily_clicks"
'
```

Verify account, link and click counts against the backup snapshot before using a restored database.

## Deployment and tests

The live stack uses Render, Neon PostgreSQL and Render Key Value. See [render.yaml](render.yaml) for service definitions. The deployment branch is `codex/linkly-deployment`. Allow extra time for the first request after an idle period.

In sync mode PostgreSQL checks link state, returns the destination and updates the lifetime count, raw events and daily total in a single redirect transaction. Dashboard trends, analytics and CSV export read daily counts. Per-IP limits allow five shortening requests per minute and 15 per minute per authentication endpoint. During Redis outages, a bounded per-process limiter takes over. Its limits are local to each API process.

[GitHub Actions](.github/workflows/test.yml) runs pytest, JavaScript syntax checks, the Docker stack and Chromium tests. It also checks PostgreSQL readiness and Redis command activity. Google identity tests simulate token verification so CI needs no personal Google account.

For local tests, install `pip install -r requirements-dev.txt playwright` and `python -m playwright install chromium`. Point `TEST_DATABASE_URL` at a **disposable PostgreSQL database** named `url_shortener_test` before running `python -m pytest -q`. With the local stack running, `python e2e/browser.py` creates a unique account, exercises link management and removes the sample link. Set `LINKLY_SCREENSHOTS` to an existing output directory to capture desktop and mobile views.

### Streams integration test

Run `python tests/check_live_streams.py` with Docker Desktop running. It uses a unique Compose project, migrates a disposable database, exercises cached redirects and duplicate delivery with Redis 7, then removes the test stack. It does not bind a host port. The reported timings use the in-process FastAPI test client.

### Redirect concurrency checks

Run `python -m pytest -q tests/test_api.py -k concurrent --durations=10` against the disposable test database. Each case sends 64 redirects with 1, 16 or 32 workers. The tests reject Redis access and verify the destination, lifetime count, raw events and daily totals.

For local HTTP measurements, create a disposable link in the local dashboard and run `python -m app.benchmark CODE https://example.org/ --workers 32 --requests 768` using its code and exact destination. This increments the link's counters. The benchmark only contacts the local server and never follows redirects.

[License](LICENSE)
