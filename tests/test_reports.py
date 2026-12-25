import csv
from datetime import datetime, timezone, timedelta
from app.models import URL, User, ClickEvent


def test_reports(auth_client, test_db):
    db = test_db
    owner = db.query(User).one()
    stranger = User(email="other@example.org", hashed_password="unused")
    db.add(stranger)
    db.flush()
    links = [URL(user_id=owner.id, short_code=f"Tag_{i}", original_url="https://example.org/") for i in range(26)]
    db.add_all(links + [URL(user_id=stranger.id, short_code="Tag_other", original_url="https://example.org/")])
    db.flush()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    for age in [0, 0, 7, 30]:
        db.add(ClickEvent(url_id=links[1].id, clicked_at=now-timedelta(days=age)))
    links[1].click_count = 4
    db.commit()
    c = auth_client
    assert len(c.get("/api/urls").json()) == 25
    assert c.get("/api/urls?limit=101").status_code == 422
    response = c.get("/api/urls?q=tag_1&offset=10&limit=10")
    assert len(response.json()) == 1
    assert response.headers["x-account-links"] == "26"
    assert response.headers["x-account-clicks"] == "4"
    assert response.headers["x-matching-links"] == "11"
    assert c.get("/api/urls?q=%25").json() == []
    for days, expected in [(7,2), (14,3), (30,3)]:
        r = c.get(f"/api/export.csv?q=tag_&days={days}")
        rows = list(csv.DictReader(r.text.splitlines()))
        assert len(rows) == 26 * days
        assert all(row["short_code"] != "Tag_other" for row in rows)
        assert sum(int(row["clicks"]) for row in rows) == expected
        assert len({row["date_utc"] for row in rows}) == days
    assert len(c.get("/api/export.csv?q=tag_1&days=7").text.splitlines()) == 78
    assert c.get("/api/export.csv?days=8").status_code == 422


def test_private_export(test_client):
    assert test_client.get("/api/export.csv").status_code == 401


def test_status_and_trends(auth_client, test_db):
    c = auth_client
    for code in ["active-link", "paused-link", "expired-link"]:
        assert c.post("/api/shorten", json={"url":"https://example.org/", "alias":code}).status_code == 201
    assert c.get("/active-link", follow_redirects=False).status_code == 302
    assert c.patch("/api/urls/paused-link", json={"enabled":False}).is_success
    test_db.query(URL).filter_by(short_code="expired-link").one().expires_at = datetime.now(timezone.utc) - timedelta(days=1)
    test_db.commit()
    for state in ["active", "paused", "expired"]:
        r = c.get("/api/urls",params={"state":state})
        assert r.headers["x-count-all"] == "3"
        assert r.headers["x-matching-links"] == "1"
        item, = r.json()
        assert item["short_code"] == state + "-link"
        assert item["week"] == [0]*6 + [int(state == "active")]
        rows = list(csv.DictReader(c.get("/api/export.csv",params={"days":7,"state":state}).text.splitlines()))
        assert [row["short_code"] for row in rows] == [item["short_code"]]*7
        assert [int(row["clicks"]) for row in rows] == item["week"]
    assert c.get("/api/urls?state=other").status_code == 422


def test_cursor_stays_stable_with_inserts_and_deleted_anchor(auth_client, test_db):
    owner = test_db.query(User).one()
    other = User(email="not-owner@example.org")
    test_db.add(other)
    test_db.flush()
    for i in range(8):
        test_db.add(URL(user_id=other.id if i == 4 else owner.id, short_code=f"key-{i}",
                        enabled=i != 3, original_url="https://example.org/"))
    test_db.commit()

    query = "/api/urls?limit=2&q=key-&state=active"
    page = auth_client.get(query)
    assert [r["short_code"] for r in page.json()] == ["key-7", "key-6"]
    assert page.headers["X-Matching-Links"] == "6"
    cursor = page.headers["X-Next-Cursor"]
    assert auth_client.delete("/api/urls/key-6").is_success
    for i in (8, 9):
        assert auth_client.post("/api/shorten", json={
            "alias": f"key-{i}", "url": "https://example.org/"
        }).is_success
    page = auth_client.get(query + "&cursor=" + cursor)
    assert [r["short_code"] for r in page.json()] == ["key-5", "key-2"]
    assert page.headers["X-Matching-Links"] == "7"
    last = auth_client.get(query + "&cursor=" + page.headers["X-Next-Cursor"])
    assert [r["short_code"] for r in last.json()] == ["key-1", "key-0"]
    assert "X-Next-Cursor" not in last.headers
    for bad in ("0", "-1", "abc", str(2**63), "10&offset=1"):
        assert auth_client.get(query + "&cursor=" + bad).status_code == 422


def test_all_reports_survive_raw_event_retention(auth_client, test_db):
    result = auth_client.post("/api/shorten", json={"url": "https://example.org/"})
    code = result.json()["short_code"]
    assert auth_client.get(f"/{code}", follow_redirects=False).status_code == 302
    test_db.query(ClickEvent).delete()
    test_db.commit()
    item, = auth_client.get("/api/urls").json()
    assert item["week"] == [0] * 6 + [1]
    daily = auth_client.get(f"/api/analytics/{code}/advanced").json()
    assert daily["total_clicks"] == 1
    assert daily["daily_clicks"][-1]["clicks"] == 1
    rows = list(csv.DictReader(auth_client.get("/api/export.csv").text.splitlines()))
    assert len(rows) == 30
    assert sum(int(row["clicks"]) for row in rows) == 1
