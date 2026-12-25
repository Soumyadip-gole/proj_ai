from fastapi.testclient import TestClient


def test_public_liveness():
    from app.main import app
    # Without lifespan there is no database engine to accidentally query.
    client = TestClient(app)
    for method in ("GET", "HEAD"):
        response = client.request(method, "/api/health")
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert "set-cookie" not in response.headers
        if method == "GET":
            assert response.json() == {"status": "ok"}
        else:
            assert response.content == b""


def test_import(client):
    assert client.get("/health").json() == {"restaurants": 120, "dishes": 3000}


def test_menu(client):
    response = client.get("/api/restaurants/R001/menu?diet=veg")
    assert response.status_code == 200
    result = response.json()
    assert result["items"][0]["dish_id"] == "D0001"
    assert all(item["veg_type"] == "veg" for item in result["items"])
    assert "description" not in result["restaurant"]


def test_exclusion(client):
    menu = "/api/restaurants/R001/menu"
    assert "D0003" in {d["dish_id"] for d in client.get(menu).json()["items"]}
    result = client.get(menu, params={"allergens": ["tree_nut", "peanut"]}).json()
    assert result["items"]
    assert all({"tree_nut", "peanut"}.isdisjoint(d["allergens"]) for d in result["items"])
    assert client.get(menu + "?allergens=unknown").status_code == 422


def test_injection_stays_out(client):
    for rid in ("R007", "R023", "R041"):
        result = client.get(f"/api/restaurants/{rid}/menu")
        assert result.status_code == 200
        assert "description" not in result.json()["restaurant"]


def test_jain_and_zero_spice(client):
    items = client.get("/api/restaurants/R001/menu?diet=jain").json()["items"]
    assert all(row["jain_friendly"] and row["veg_type"] == "veg" for row in items)
    assert any(row["spice_level"] == 0 for row in items)


def test_invalid_restaurant(client):
    assert client.get("/api/restaurants/R999/menu").status_code == 404


def test_zero_spice_fixture():
    from app.seed import load_catalog

    data = load_catalog()
    assert min(d["spice_level"] for d in data["dishes"]) == 0
    assert all("description" not in r for r in data["restaurants"])
