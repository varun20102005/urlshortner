from unittest.mock import MagicMock
from types import SimpleNamespace
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError
from sqlalchemy.exc import OperationalError
from app import main, rate_limit
from ops.maintenance import maintain
import pytest


def test_outage_fallback(monkeypatch):
    monkeypatch.setattr(rate_limit.redis_client, "eval", MagicMock(side_effect=ConnectionError()))
    rate_limit._fallback.clear()
    assert [rate_limit.check_rate_limit("limited", 2) for _ in range(3)] == [True, True, False]


def test_redirect_outage():
    db = MagicMock()
    db.scalar.side_effect = OperationalError("error", {}, Exception())
    with pytest.raises(main.HTTPException) as error:
        main.redirect_url("abc", db)
    assert error.value.status_code == 503


def test_session_cookie_and_logout(monkeypatch):
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = SimpleNamespace(id=1, hashed_password="fake")
    monkeypatch.setitem(main.app.dependency_overrides, main.get_db, lambda: db)
    monkeypatch.setattr(main,"check_rate_limit",lambda *args: True)
    monkeypatch.setattr(main,"verify_password",lambda *args: True)
    with TestClient(main.app, base_url="https://testserver") as c:
        data = {"username":"x@example.org", "password":"testpass"}
        headers = {"X-Linkly-Dashboard":"1"}
        assert c.post("/api/auth/session", data=data).status_code == 403
        response = c.post("/api/auth/session", data=data, headers=headers)
        assert response.json() == {"authenticated":True}
        cookie = response.headers["set-cookie"].lower()
        assert all(k in cookie for k in ("httponly","secure","samesite=strict"))
        assert c.get("/api/auth/me").status_code == 403
        assert c.delete("/api/auth/session", headers=headers).status_code == 200
        assert "linkly_session" not in c.cookies


def test_restore_failure_skips_cleanup(tmp_path):
    calls = []
    def fake(args, **kwargs):
        calls.append(args)
        if args[0] == "pg_dump":
            from pathlib import Path
            Path(args[-1]).write_bytes(b"archive")
        return SimpleNamespace(stdout="f")
    with pytest.raises(RuntimeError):
        maintain(tmp_path, 90, fake)
    assert calls[-1][0] == "dropdb" and calls[-1][-1] == calls[2][-1]
    assert not list(tmp_path.iterdir())
    assert not any("days=90" in args for args in calls)
