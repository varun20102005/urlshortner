import json
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from redis.exceptions import ConnectionError, TimeoutError
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import SQLAlchemyError

from app import main, streams


@pytest.fixture
def client(monkeypatch):
    mock = MagicMock()
    mock.get.return_value = json.dumps([4, "https://example.org", None])
    monkeypatch.setattr(main, "redis_client", mock)
    monkeypatch.setenv("CLICK_MODE", "streams")
    return mock


def test_cache_hit_avoids_database(client):
    response = main.redirect_url("abc", None)
    assert response.status_code == 302
    assert response.headers["location"] == "https://example.org"
    assert client.xadd.call_args.args[1]["url_id"] == "4"


def test_miss_fills_cache(client):
    client.get.return_value = None
    db = MagicMock()
    db.scalar.return_value = SimpleNamespace(enabled=True, id=4, original_url="https://example.org", expires_at=None)
    main.redirect_url("abc", db)
    assert "FOR SHARE" in str(db.scalar.call_args.args[0].compile(dialect=postgresql.dialect()))
    assert client.set.call_args.kwargs == {"ex": 60, "nx": True}
    client.get.return_value = client.set.call_args.args[1]
    main.redirect_url("abc", db)
    db.scalar.assert_called_once()
    assert client.xadd.call_count == 2


def test_expired_hit(client):
    client.get.return_value = json.dumps([4, "https://example.org", time.time()-1])
    with pytest.raises(main.HTTPException) as err:
        main.redirect_url("abc", None)
    assert err.value.status_code == 410
    client.xadd.assert_not_called()


def test_missing_code(client):
    client.get.return_value = None
    db = MagicMock()
    db.scalar.return_value = None
    with pytest.raises(main.HTTPException) as err:
        main.redirect_url("abc", db)
    assert err.value.status_code == 404
    client.xadd.assert_not_called()


def test_cache_outage(client):
    client.get.side_effect = ConnectionError()
    db = MagicMock()
    db.scalar.return_value = "https://example.org"
    assert main.redirect_url("abc", db).status_code == 302
    db.scalar.assert_called_once_with(main.RECORD_REDIRECT, {"code": "abc"})
    client.xadd.assert_not_called()


def test_ambiguous_enqueue_reuses_uuid(client):
    client.xadd.side_effect = TimeoutError()
    db = MagicMock()
    main.redirect_url("abc", db)
    assert json.loads(db.execute.call_args.args[1]["events"]) == [client.xadd.call_args.args[1]]


def test_delete_invalidates_before_commit(client):
    db = MagicMock()
    owner = SimpleNamespace(id=1)
    client.delete.side_effect = ConnectionError()
    with pytest.raises(main.HTTPException) as err:
        main.delete_url("abc", db, owner)
    assert err.value.status_code == 503
    db.commit.assert_not_called()
    db.delete.assert_not_called()
    client.delete.side_effect = None
    main.delete_url("abc", db, owner)
    db.query.return_value.filter.return_value.with_for_update.assert_called()
    client.delete.assert_called_with(streams.key("abc"))
    db.commit.assert_called_once()


def test_commit_failure_leaves_message_pending(client):
    engine = MagicMock()
    tx = engine.begin.return_value
    tx.__exit__.side_effect = SQLAlchemyError()
    with pytest.raises(SQLAlchemyError):
        streams.flush(client, engine, [("1-0", {})])
    client.pipeline.assert_not_called()
    tx.__exit__.side_effect = None
    streams.flush(client, engine, [("1-0", {})])
    pipe = client.pipeline.return_value.__enter__.return_value
    pipe.xack.assert_called_once_with(streams.STREAM, streams.GROUP, "1-0")
    pipe.xdel.assert_called_once_with(streams.STREAM, "1-0")
    pipe.execute.assert_called_once()


def test_worker_reclaims_then_reads_new_events(client):
    engine = MagicMock()
    client.xautoclaim.side_effect = [("0-0", [("1-0", {})], []), StopIteration]
    client.xreadgroup.return_value = [(streams.STREAM, [("2-0", {})])]
    with pytest.raises(StopIteration):
        streams.run(client, engine)
    assert engine.begin.call_count == 2
    assert client.pipeline.call_count == 2
