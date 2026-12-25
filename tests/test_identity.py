import pytest
from app import google_login


@pytest.mark.parametrize("email", ["no-at", "x@@example.org", ".a@example.com",
                                    "a..b@example.com", "a@localhost", "a@bad-.org",
                                    "Name <user@example.org>", "a@example..org"])
def test_invalid_email(test_client, email):
    assert test_client.post("/api/auth/register", json={"email":email,"password":"password123"}).status_code == 422
    assert test_client.post("/api/auth/login", data={"username":email,"password":"password123"}).status_code == 422


def test_normalized_login(test_client):
    c = test_client
    assert c.post("/api/auth/register",json={"email":" A+tag@Example.org ","password":"password123"}).status_code == 201
    assert c.post("/api/auth/login",data={"username":"a+tag@example.org","password":"password123"}).is_success


@pytest.fixture
def identity(test_client, monkeypatch):
    test_client.base_url = "https://testserver"
    monkeypatch.setenv("GOOGLE_CLIENT_ID", google_login.CLIENT_ID)
    config = test_client.get("/api/auth/google/config").json()
    claims = dict(sub="identity-01",email="person@example.org",email_verified=True,nonce=config["nonce"])
    def verify(token, request, audience):
        assert audience == config["client_id"]
        if token != "verified":
            raise ValueError()
        return claims
    monkeypatch.setattr(google_login.id_token, "verify_oauth2_token", verify)
    return claims


def test_google_login(test_client, identity):
    c = test_client
    payload = {"credential":"verified"}
    assert c.post("/api/auth/google",json={"credential":"bad"}).status_code == 401
    identity["email_verified"] = False
    assert c.post("/api/auth/google",json=payload).status_code == 401
    identity["email_verified"] = True
    token = c.post("/api/auth/google",json=payload).json()["access_token"]
    headers = {"Authorization":"Bearer "+token}
    first = c.get("/api/auth/me",headers=headers).json()
    assert first["email"] == identity["email"]
    assert c.post("/api/auth/google",json=payload).status_code == 401
    identity["nonce"] = c.get("/api/auth/google/config").json()["nonce"]
    identity["email"] = "changed@example.org"
    token = c.post("/api/auth/google",json=payload).json()["access_token"]
    assert c.get("/api/auth/me",headers={"Authorization":"Bearer "+token}).json()["id"] == first["id"]
    assert c.post("/api/auth/login",data={"username":first["email"],"password":"notreal"}).status_code == 401


def test_link_requires_password(test_client, identity):
    c = test_client
    user = c.post("/api/auth/register",json={"email":identity["email"],"password":"password123"}).json()
    payload = {"credential":"verified"}
    assert c.post("/api/auth/google",json=payload).headers["X-Link-Required"] == "true"
    assert c.post("/api/auth/google",json=dict(payload,password="incorrect")).status_code == 401
    result = c.post("/api/auth/google",json=dict(payload,password="password123"))
    headers = {"Authorization":"Bearer "+result.json()["access_token"]}
    assert c.get("/api/auth/me",headers=headers).json()["id"] == user["id"]


def test_wrong_nonce(test_client, identity):
    identity["nonce"] = "not-matched"
    assert test_client.post("/api/auth/google",json={"credential":"verified"}).status_code == 401


def test_google_dashboard_session(test_client, identity):
    headers = {"X-Linkly-Dashboard": "1"}
    result = test_client.post("/api/auth/google/session", headers=headers, json={"credential": "verified"})
    assert result.json() == {"authenticated": True}
    assert "httponly" in result.headers["set-cookie"].lower()
    assert test_client.get("/api/auth/me", headers=headers).json()["email"] == identity["email"]
    assert test_client.delete("/api/auth/session", headers=headers).is_success
    assert test_client.get("/api/auth/me", headers=headers).status_code == 401
