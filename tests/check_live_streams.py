"""Run from the project folder with python tests/check_live_streams.py."""
import os
from pathlib import Path
import secrets
import subprocess
import sys

CHECK = """
import json
import subprocess
import sys
import time

from fastapi.testclient import TestClient
from sqlalchemy import event, text
from app import main, streams
from app.database import engine

redis = main.redis_client
code = "teststream"
target = "https://example.invalid/test"
with engine.begin() as db:
    db.execute(text("INSERT INTO users(email, hashed_password) VALUES ('test@example.invalid', 'unused')"))
    db.execute(text("INSERT INTO urls(short_code, original_url, user_id, click_count) VALUES (:code, :url, 1, 0)"), dict(code=code, url=target))

def counts():
    with engine.connect() as db:
        return tuple(db.execute(text('''
            SELECT click_count, (SELECT count(*) FROM click_events),
                   (SELECT coalesce(sum(clicks),0) FROM daily_clicks),
                   (SELECT count(*) FROM stream_receipts) FROM urls
        ''')).one())

with TestClient(main.app, follow_redirects=False) as http:
    assert not redis.exists(streams.key(code))
    start = time.perf_counter()
    first = http.get("/" + code)
    cold = time.perf_counter() - start
    assert first.status_code == 302 and first.headers["location"] == target
    assert json.loads(redis.get(streams.key(code)))[1] == target
    assert 0 < redis.ttl(streams.key(code)) <= 60
    print("PASS cache fill and TTL")
    # Fail if any warm redirect tries to open a PostgreSQL connection.
    def deny_checkout(*args):
        raise AssertionError("Unexpected database access on cache hit")
    event.listen(engine, "checkout", deny_checkout)
    try:
        start = time.perf_counter()
        for _ in range(20):
            response = http.get("/" + code)
            assert response.status_code == 302 and response.headers["location"] == target
        warm = (time.perf_counter() - start) / 20
    finally:
        event.remove(engine, "checkout", deny_checkout)
    print(f"PASS 20 cached redirects without PostgreSQL. In-process cold {cold*1000:.2f} ms, warm mean {warm*1000:.2f} ms")
    assert counts() == (0,0,0,0)
    assert redis.xlen(streams.STREAM) == 21
    redis.xadd(streams.STREAM, redis.xrange(streams.STREAM, count=1)[0][1])
    worker = subprocess.Popen([sys.executable, "-m", "app.streams"])
    try:
        for _ in range(100):
            if worker.poll() is not None:
                raise RuntimeError("Worker exited prematurely")
            if redis.xlen(streams.STREAM) == 0:
                break
            time.sleep(.1)
        assert redis.xlen(streams.STREAM) == 0
        assert counts() == (21,21,21,21), counts()
        print("PASS worker drained 22 messages and recorded 21 distinct clicks in all counters")
    finally:
        worker.terminate()
        worker.wait(timeout=10)
"""


def main():
    root = Path(__file__).resolve().parents[1]
    project = "linklytest" + secrets.token_hex(6)
    env = dict(os.environ, CLICK_MODE="streams", POSTGRES_PASSWORD=secrets.token_hex(24),
               JWT_SECRET_KEY=secrets.token_hex(32))
    command = ["docker", "compose", "-p", project, "-f", "compose.yaml"]

    def compose(*args, data=None):
        subprocess.run(command + list(args), cwd=root, env=env, input=data,
                       text=True, check=True)

    compile(CHECK, "<live-check>", "exec")
    compose("config", "--quiet")
    if "--validate-only" in sys.argv:
        print("Compose configuration and test syntax valid")
        return
    subprocess.run(["docker", "version", "--format", "{{.Server.Version}}"], check=True)
    print("Isolated local project", project, flush=True)
    try:
        compose("build", "api")
        compose("up", "-d", "--wait", "--wait-timeout", "90", "db", "redis")
        run = ["run", "--rm", "--no-deps", "-T", "api", "python"]
        compose(*run, "-m", "app.migrate")
        compose(*run, "-", data=CHECK)
    finally:
        compose("down", "--volumes", "--rmi", "local")


if __name__ == "__main__":
    main()
