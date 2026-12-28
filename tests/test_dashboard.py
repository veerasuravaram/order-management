import pytest

from .conftest import add_item, add_vendor


@pytest.fixture
def stock(admin):
    acme, bolt = add_vendor(admin, name="Acme"), add_vendor(admin, name="Bolt")
    add_vendor(admin, name="No items")
    add_item(admin, acme["id"], name="Cups", type="Packaging", qty=10, reorder_at=4)
    add_item(admin, acme["id"], name="Beans", type="Food", qty=4, reorder_at=4)
    add_item(admin, bolt["id"], name="Flour", type="Food", qty=1.5, reorder_at=5)
    return {"acme": acme["id"], "bolt": bolt["id"]}


def names(session, **params):
    response = session.get("/api/dashboard", params=params)
    assert response.status_code == 200, response.text
    return [item["name"] for item in response.json()["items"]]


def test_shows_all_stock(either_role, stock):
    data = either_role.get("/api/dashboard").json()
    assert [(i["name"], i["low"]) for i in data["items"]] == [
        ("Beans", True), ("Cups", False), ("Flour", True),
    ]
    assert (data["total_items"], data["low_items"]) == (3, 2)
    assert [v["name"] for v in data["vendors"]] == ["Acme", "Bolt"]
    assert data["types"] == ["Food", "Packaging"]


def test_filters(admin, stock):
    assert names(admin, vendor_id=stock["acme"]) == ["Beans", "Cups"]
    assert names(admin, type="Food") == ["Beans", "Flour"]
    assert names(admin, low_stock=True) == ["Beans", "Flour"]
    assert names(admin, vendor_id=stock["acme"], type="Food", low_stock=True) == ["Beans"]
    assert names(admin, vendor_id=stock["bolt"], type="Packaging") == []


def test_totals_and_choices_ignore_filters(admin, stock):
    data = admin.get("/api/dashboard", params={"type": "Food"}).json()
    assert data["total_items"] == 3 and data["types"] == ["Food", "Packaging"]


def test_empty_dashboard(admin):
    data = admin.get("/api/dashboard").json()
    assert data == {"items": [], "total_items": 0, "low_items": 0, "vendors": [], "types": []}


def test_dashboard_needs_login_and_valid_filters(client, admin):
    assert client.get("/api/dashboard").status_code == 401
    assert admin.get("/api/dashboard", params={"vendor_id": "x"}).status_code == 422
