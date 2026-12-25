import os
import fakeredis
from sqlalchemy.engine import make_url

test_url = os.environ["TEST_DATABASE_URL"]
if make_url(test_url).database != "url_shortener_test":
    raise RuntimeError("Use a disposable url_shortener_test database")
os.environ["CLICK_MODE"] = "sync"
os.environ["DATABASE_URL"] = test_url
os.environ["JWT_SECRET_KEY"] = "test-only-secret"
import app.cache as cache
cache.redis_client = fakeredis.FakeRedis(decode_responses=True)
import pytest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, event
from sqlalchemy.orm import sessionmaker

from app.database import DATABASE_URL, get_db
from app.main import app
from app.models import URL, ClickEvent, User
from app.cache import redis_client

TEST_DATABASE_URL = make_url(DATABASE_URL).set(database="url_shortener_test")
test_engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True)


@event.listens_for(test_engine, "connect")
def set_test_db_utc_timezone(dbapi_connection, _connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("SET TIME ZONE 'UTC'")
    cursor.close()
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

from app.migrate import upgrade

upgrade()


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

previous_override = app.dependency_overrides.get(get_db)
app.dependency_overrides[get_db] = override_get_db


def clean_test_redis():
    redis_client.flushdb()

@pytest.fixture(autouse=True)
def clean_test_database():
    with test_engine.begin() as connection:
        connection.execute(delete(ClickEvent))
        connection.execute(delete(URL))
        connection.execute(delete(User))
    clean_test_redis()
    yield
    with test_engine.begin() as connection:
        connection.execute(delete(ClickEvent))
        connection.execute(delete(URL))
        connection.execute(delete(User))
    clean_test_redis()


@pytest.fixture
def test_client():
    with TestClient(app) as client:
        yield client


@pytest.fixture
def auth_client(test_client):
    # Register and login a test user; this fixture is separate so auth tests
    # can still use the unauthenticated test_client fixture.
    registration = test_client.post(
        "/api/auth/register",
        json={"email": "pytest-linkly@example.com", "password": "testpassword123"},
    )
    assert registration.status_code in (200, 201), registration.text

    login = test_client.post(
        "/api/auth/login",
        data={"username": "pytest-linkly@example.com", "password": "testpassword123"},
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    test_client.headers.update({"Authorization": f"Bearer {token}"})
    return test_client


@pytest.fixture
def test_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="session", autouse=True)
def restore_dependency_overrides():
    yield
    if previous_override is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous_override
    test_engine.dispose()
