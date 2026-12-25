from sqlalchemy import text

PROFILE = {"city": "Bengaluru", "diet": "veg", "allergens": ["peanut"], "budget": 500}


def test_fresh_identity(client):
    tokens = []
    for _ in range(2):
        response = client.post("/api/eval/token", json=PROFILE)
        assert response.status_code == 200
        assert list(response.json()) == ["token"]
        tokens.append(response.json()["token"])
    assert tokens[0] != tokens[1]
    from app.identity import resolve, profile_for
    with client.app.state.db.begin() as conn:
        first, second = [resolve(conn, token, "eval") for token in tokens]
        assert first != second
        assert profile_for(conn, first)["budget"] == 500
        conn.execute(text("UPDATE genie.profiles SET budget=800 WHERE owner=:id"), {"id": first})
        assert profile_for(conn, second)["budget"] == 500
        assert resolve(conn, tokens[0], "web") is None
        conn.execute(text("UPDATE genie.sessions SET expires_at=now() WHERE owner=:id"), {"id": first})
        assert resolve(conn, tokens[0], "eval") is None


def test_reject_invalid(client):
    with client.app.state.db.connect() as conn:
        count = text("SELECT count(*) FROM genie.users")
        before = conn.scalar(count)
        for changes in ({"city": "London"}, {"budget": True}, {"budget": None},
                        {"diet": "egg"}, {"allergens": ["unknown"]}, {"owner": 7}):
            response = client.post("/api/eval/token", json=PROFILE | changes)
            assert response.status_code == 422
            assert response.json()["error"]["code"] == "INVALID_PROFILE"
        assert conn.scalar(count) == before

def test_session_boundary(client, monkeypatch):
    from uuid import uuid4

    ids = {"a@example.org": uuid4(), "b@example.org": uuid4()}

    class Auth:
        def login(self, email, password):
            return ids[email]

        signup = login

    monkeypatch.setenv("APP_ORIGIN", "https://testserver")
    monkeypatch.setattr(client.app.state, "provider", Auth(), raising=False)
    client.base_url = "https://testserver"
    client.headers["Origin"] = "https://testserver"
    credentials = {"email": "a@example.org", "password": "test-only-password"}
    assert client.post("/api/auth/signup", json=credentials).status_code == 200
    assert next(iter(client.cookies.jar)).has_nonstandard_attr("HttpOnly")
    saved = PROFILE | {"version": 0, "address": "Sample Road", "lat": 12.97, "lng": 77.59}
    assert client.patch("/api/profile", json=saved).status_code == 200
    assert client.patch("/api/profile", json=saved).status_code == 409
    assert client.patch("/api/profile", json=saved, headers={"Origin": "https://example.org"}).status_code == 403
    assert client.post("/api/auth/login", json=credentials | {"email": "b@example.org"}).status_code == 200
    assert client.get("/api/profile").status_code == 404
    assert client.patch("/api/profile", json=saved | {"address": "Other Road"}).status_code == 200
    assert client.post("/api/auth/login", json=credentials).status_code == 200
    assert client.get("/api/profile").json()["address"] == "Sample Road"
    old = client.cookies.get("session")
    assert client.post("/api/auth/logout").status_code == 200
    client.cookies.set("session", old)
    assert client.get("/api/profile").status_code == 401


def test_aliases_and_omitted_budget(client):
    from app.identity import resolve, profile_for
    data = {"city": "bangalore", "diet": "eggetarian", "allergens": ["peanuts", "tree nuts"]}
    token = client.post("/api/eval/token", json=data).json()["token"]
    with client.app.state.db.connect() as conn:
        saved = profile_for(conn, resolve(conn, token, "eval"))
        assert saved["city"] == "Bengaluru"
        assert saved["allergens"] == ["peanut", "tree_nut"]
        assert saved["budget"] is None
        assert saved["lat"] and saved["lng"]

def test_demo_starts_fresh_and_never_reuses_a_profile(client, monkeypatch):
    monkeypatch.setenv("APP_ORIGIN", "https://testserver")
    client.base_url = "https://testserver"
    assert client.post("/api/auth/demo", json={}).status_code == 403
    client.headers["Origin"] = "https://testserver"
    first = client.post("/api/auth/demo", json={})
    assert first.status_code == 200
    assert first.headers["cache-control"] == "no-store"
    assert first.json()["profile"]["city"] == "Bengaluru"
    session = client.cookies["session"]
    assert client.get("/api/orders").json() == {"orders": []}
    changed = PROFILE | {"city": "Pune", "version": first.json()["profile"]["version"],
                         "address": "Demo Road", "lat": 18.52, "lng": 73.85}
    assert client.patch("/api/profile", json=changed).status_code == 200
    assert client.post("/api/auth/demo", json={}).json()["profile"]["city"] == "Bengaluru"
    assert client.cookies["session"] != session
    assert client.get("/api/profile", headers={"Cookie": "session=" + session}).status_code == 401
    assert client.post("/api/auth/logout", json={}).status_code == 200
    assert client.get("/api/profile").status_code == 401
