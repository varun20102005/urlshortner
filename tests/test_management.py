from app.cache import redis_client

def test_management(auth_client):
    c = auth_client
    data = dict(alias="my-link", url="https://example.org/")
    assert c.post("/api/shorten", json=data).status_code == 201
    assert c.post("/api/shorten", json=data).status_code == 409
    assert c.post("/api/shorten", json=dict(data,alias="dashboard")).status_code == 409
    path = "/api/urls/my-link"
    assert b"<svg" in c.get(path+"/qr").content
    assert c.patch(path,json={"url":"https://new.example.org/"}).is_success
    redis_client.set("url:my-link", data["url"])
    for i in range(2):
        assert c.get("/my-link",follow_redirects=False).headers["location"] == "https://new.example.org/"
    assert c.patch(path,json={"enabled":False}).is_success
    assert c.get("/my-link",follow_redirects=False).status_code == 404
    assert c.get("/api/urls?limit=1").json()[0]["total_clicks"] == 2
    assert c.get("/api/urls?offset=1").json() == []

    assert c.patch(path,json={"enabled":True}).is_success
    assert c.get("/my-link",follow_redirects=False).status_code == 302
    assert c.delete(path).is_success
    redis_client.set("url:my-link", data["url"])
    assert c.get("/my-link",follow_redirects=False).status_code == 404


def test_login_rate_limit(test_client):
    for i in range(16):
        r = test_client.post("/api/auth/login",data={"username":"unknown@example.org","password":"invalid"})
        assert r.status_code == (429 if i == 15 else 401)
    assert r.headers["retry-after"] == "60"


def test_public_dashboard_and_origin(auth_client, monkeypatch):
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://links.example.org/")
    assert auth_client.get("/", headers={"Accept":"text/html"}).url.path == "/dashboard"
    result = auth_client.post("/api/shorten", json={"url":"https://example.org"}).json()
    assert result["short_url"] == "https://links.example.org/" + result["short_code"]
