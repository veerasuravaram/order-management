import uuid

import pytest

from .conftest import add_item, add_vendor, item_body

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 50
JPG = b"\xff\xd8\xff\xe0" + b"0" * 50


@pytest.mark.parametrize("path", ["/api/vendors", "/api/items"])
def test_login_is_required(client, path):
    one = f"{path}/{uuid.uuid4()}"
    assert client.get(path).status_code == 401
    assert client.post(path, json={}).status_code == 401
    assert client.get(one).status_code == 401
    assert client.put(one, json={}).status_code == 401
    assert client.delete(one).status_code == 401


def test_temporary_password_blocks_everything_else(app, specialist):
    db = app.state.open_db()
    db.execute("UPDATE users SET must_change_password = 1 WHERE username = 'sam'")
    db.close()
    assert specialist.get("/api/items").status_code == 403
    assert specialist.get("/api/vendors").status_code == 403
    assert specialist.get("/api/auth/me").status_code == 200


def test_vendor_crud(either_role):
    vendor = add_vendor(either_role, name="  Acme  ", contact_person="Jo", address="1 Main St")
    uuid.UUID(vendor["id"])
    assert vendor["name"] == "Acme"
    url = f"/api/vendors/{vendor['id']}"
    changed = either_role.put(url, json={"name": "Bolt Co"})
    assert changed.json()["name"] == "Bolt Co" and changed.json()["address"] == ""
    assert either_role.get(url).json()["name"] == "Bolt Co"
    assert [v["name"] for v in either_role.get("/api/vendors").json()] == ["Bolt Co"]
    assert either_role.delete(url).status_code == 204
    assert either_role.get(url).status_code == 404
    assert either_role.put(url, json={"name": "x"}).status_code == 404
    assert either_role.delete(url).status_code == 404


def test_item_crud(either_role):
    vendor = add_vendor(either_role)
    item = add_item(either_role, vendor["id"], qty=2.5, unit="kg", used_for="Drinks")
    uuid.UUID(item["id"])
    assert item["qty"] == 2.5 and item["vendor_name"] == "Acme" and item["low"] is True
    url = f"/api/items/{item['id']}"
    changed = either_role.put(url, json=item_body(vendor["id"], qty=99)).json()
    assert changed["qty"] == 99 and changed["low"] is False and changed["used_for"] == ""
    assert len(either_role.get("/api/items").json()) == 1
    assert either_role.delete(url).status_code == 204
    assert either_role.get(url).status_code == 404
    assert either_role.put(url, json=item_body(vendor["id"])).status_code == 404
    assert either_role.delete(url).status_code == 404


@pytest.mark.parametrize(
    "changes",
    [
        {"qty": -1}, {"reorder_at": -0.01}, {"qty": "lots"}, {"qty": None},
        {"name": "   "}, {"name": "x" * 121}, {"type": ""}, {"unit": ""},
        {"vendor_id": "not-a-guid"},
    ],
)
def test_bad_items_are_refused(admin, changes):
    vendor = add_vendor(admin)
    good = add_item(admin, vendor["id"])
    bad = {**item_body(vendor["id"]), **changes}
    assert admin.post("/api/items", json=bad).status_code == 422
    assert admin.put(f"/api/items/{good['id']}", json=bad).status_code == 422
    assert admin.get("/api/items").json() == [good]


def test_not_a_number_is_refused(admin):
    vendor = add_vendor(admin)
    for value in ("NaN", "Infinity"):
        raw = (
            '{"name":"a","type":"b","unit":"kg","reorder_at":0,'
            f'"vendor_id":"{vendor["id"]}","qty":{value}}}'
        )
        response = admin.post(
            "/api/items", content=raw, headers={"Content-Type": "application/json"}
        )
        assert response.status_code == 422


def test_zero_is_allowed_and_equal_counts_as_low(admin):
    vendor = add_vendor(admin)
    assert add_item(admin, vendor["id"], qty=0, reorder_at=0)["low"] is True
    assert add_item(admin, vendor["id"], qty=4, reorder_at=4)["low"] is True
    assert add_item(admin, vendor["id"], qty=4.1, reorder_at=4)["low"] is False


def test_item_needs_a_real_vendor(admin):
    response = admin.post("/api/items", json=item_body(str(uuid.uuid4())))
    assert response.status_code == 400
    assert response.json()["error"] == "Choose a vendor that exists."


def test_vendor_with_items_cannot_be_deleted(either_role):
    vendor = add_vendor(either_role)
    item = add_item(either_role, vendor["id"])
    url = f"/api/vendors/{vendor['id']}"
    refused = either_role.delete(url)
    assert refused.status_code == 409
    assert refused.json()["error"] == (
        "Acme still has 1 item. Delete it or move it to another vendor first."
    )
    assert either_role.get("/api/vendors").json()[0]["item_count"] == 1
    either_role.delete(f"/api/items/{item['id']}")
    assert either_role.delete(url).status_code == 204


def upload(session, url, name, data):
    return session.put(url, files={"file": (name, data)})


def test_vendor_image(either_role, settings):
    vendor = add_vendor(either_role)
    url = f"/api/vendors/{vendor['id']}/image"
    assert either_role.get(url).status_code == 404
    first = upload(either_role, url, "logo.png", PNG).json()["image_url"]
    shown = either_role.get(first)
    assert shown.content == PNG and shown.headers["content-type"] == "image/png"
    assert shown.headers["x-content-type-options"] == "nosniff"
    second = upload(either_role, url, "LOGO.JPEG", JPG).json()["image_url"]
    assert second != first
    assert either_role.get(second).headers["content-type"] == "image/jpeg"
    files = lambda: list((settings.data_dir / "uploads").iterdir())
    assert len(files()) == 1
    assert either_role.delete(url).status_code == 204
    assert files() == [] and either_role.get(url).status_code == 404
    upload(either_role, url, "logo.png", PNG)
    either_role.delete(f"/api/vendors/{vendor['id']}")
    assert files() == []


@pytest.mark.parametrize(
    "name,data,status",
    [
        ("logo.gif", b"GIF89a" + b"0" * 20, 400),
        ("logo.png", b"<script>alert(1)</script>", 400),
        ("logo.png", JPG, 400),
        ("logo.html", PNG, 400),
        ("logo.png", b"", 400),
        ("logo.png", PNG + b"0" * (2 * 1024 * 1024), 413),
        ("logo.png", PNG + b"0" * (4 * 1024 * 1024), 413),
    ],
)
def test_bad_images_are_refused(admin, settings, name, data, status):
    vendor = add_vendor(admin)
    response = upload(admin, f"/api/vendors/{vendor['id']}/image", name, data)
    assert response.status_code == status, response.text
    assert list((settings.data_dir / "uploads").iterdir()) == []


def test_image_of_exactly_2_mb_is_accepted(admin):
    vendor = add_vendor(admin)
    data = PNG + b"0" * (2 * 1024 * 1024 - len(PNG))
    assert upload(admin, f"/api/vendors/{vendor['id']}/image", "a.png", data).status_code == 200


def test_uploads_need_login(client):
    url = f"/api/vendors/{uuid.uuid4()}/image"
    assert upload(client, url, "a.png", PNG).status_code == 401
    assert client.get(url).status_code == 401


def test_sql_in_text_is_only_text(admin):
    name = "'); DROP TABLE vendors; --"
    assert add_vendor(admin, name=name)["name"] == name
    assert len(admin.get("/api/vendors").json()) == 1
