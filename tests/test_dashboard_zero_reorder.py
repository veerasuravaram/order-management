"""The dashboard must load when an item has a reorder level of 0."""

from .conftest import add_item, add_vendor


def test_dashboard_loads_with_a_zero_reorder_level(either_role, admin):
    vendor = add_vendor(admin)
    add_item(admin, vendor["id"], name="Cups", qty=10, reorder_at=4)
    add_item(admin, vendor["id"], name="Empty", qty=0, reorder_at=0)
    add_item(admin, vendor["id"], name="Spare", qty=3, reorder_at=0)

    response = either_role.get("/api/dashboard")

    assert response.status_code == 200, response.text
    # There is no ratio to a reorder level of 0.
    assert [(i["name"], i["stock_ratio"], i["low"]) for i in response.json()["items"]] == [
        ("Cups", 2.5, False), ("Empty", None, True), ("Spare", None, False),
    ]
