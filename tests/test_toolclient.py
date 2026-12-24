import httpx
import pytest
from sqlalchemy import text

from app.main import app
from test_transport import issue, server


def test_internal_token_is_scoped_and_revoked_on_success_and_error(server, monkeypatch):
    from app.identity import digest, issue as mint, resolve
    from app.toolclient import invoke, session_digest

    monkeypatch.setenv("MCP_BASE_URL", server + "/mcp")
    db = app.state.db
    token = issue(server)["Authorization"].split()[1]
    with db.begin() as conn:
        owner = resolve(conn, token, "eval")
        web = mint(conn, owner, "web")
        parent = digest(web)

    with db.begin() as conn:
        child = mint(conn, owner, "internal", parent=parent)
        conn.execute(text("UPDATE genie.sessions SET expires_at=clock_timestamp() WHERE digest=:digest"),
                     {"digest": parent})
    with httpx.Client(base_url=server, trust_env=False) as client:
        response = client.post("/mcp", headers={"Authorization": "Bearer " + child})
        assert response.status_code == 401
    with db.begin() as conn:
        conn.execute(text("DELETE FROM genie.sessions WHERE digest=:digest"), {"digest": digest(child)})
        conn.execute(text("UPDATE genie.sessions SET expires_at=clock_timestamp() + interval '10 seconds' "
                          "WHERE digest=:digest"), {"digest": parent})

    def active():
        with db.connect() as conn:
            return conn.scalar(text("SELECT count(*) FROM genie.sessions WHERE owner=:owner AND scope='internal'"),
                               {"owner": owner})

    assert invoke(db, owner, "view_cart")["items"] == []
    assert active() == 0
    binding = session_digest.set(parent)
    try:
        with pytest.raises(ValueError, match="DIET_CONFLICT"):
            invoke(db, owner, "add_to_cart", dish_id="D0002")
        assert active() == 0
        with db.begin() as conn:
            conn.execute(text("DELETE FROM genie.sessions WHERE digest=:digest"), {"digest": parent})
        with pytest.raises(ValueError, match="UNAUTHORIZED"):
            invoke(db, owner, "view_cart")
        assert active() == 0
    finally:
        session_digest.reset(binding)

    monkeypatch.setenv("MCP_BASE_URL", server + "/missing")
    with pytest.raises(ValueError, match="MCP_UNAVAILABLE"):
        invoke(db, owner, "view_cart")
    assert active() == 0
