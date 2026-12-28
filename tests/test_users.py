import uuid

import pytest
from fastapi.testclient import TestClient

from .conftest import ADMIN, log_in
from .test_vendors_items import JPG, PNG, upload

TEMP = "temporary-password"
NEW = {
    "username": "lee", "first_name": "Lee", "last_name": "Park",
    "role": "inventory_specialist", "temporary_password": TEMP,
}


def user_calls(user_id):
    one = f"/api/users/{user_id}"
    profile = {k: v for k, v in NEW.items() if k != "temporary_password"}
    return [
        ("GET", "/api/users", {}),
        ("POST", "/api/users", {"json": NEW}),
        ("GET", one, {}),
        ("PUT", one, {"json": {**profile, "role": "admin"}}),
        ("DELETE", one, {}),
        ("POST", f"{one}/reset-password", {"json": {"temporary_password": TEMP}}),
        ("GET", f"{one}/image", {}),
        ("PUT", f"{one}/image", {"files": {"file": ("a.png", PNG)}}),
        ("DELETE", f"{one}/image", {}),
    ]


def all_users(app):
    db = app.state.open_db()
    rows = [tuple(row) for row in db.execute("SELECT * FROM users ORDER BY id")]
    db.close()
    return rows


def test_inventory_specialist_cannot_use_any_user_api(app, specialist):
    own_id = specialist.get("/api/auth/me").json()["id"]
    before = all_users(app)
    for user_id in (own_id, uuid.uuid4()):
        for method, path, body in user_calls(user_id):
            response = specialist.request(method, path, **body)
            assert response.status_code == 403, f"{method} {path}"
            assert response.json() == {"error": "Only an admin can do this."}
    assert all_users(app) == before


def test_the_list_above_covers_every_user_route():
    """Fails if someone adds a user API without adding it to user_calls."""
    from server.users import router

    declared = {(m, r.path) for r in router.routes for m in r.methods}
    listed = {(m, p.replace("ID", "{user_id}")) for m, p, _ in user_calls("ID")}
    assert declared == listed


def test_visitors_cannot_use_any_user_api(client):
    for method, path, body in user_calls(uuid.uuid4()):
        assert client.request(method, path, **body).status_code == 401


def create(admin, **changes):
    response = admin.post("/api/users", json={**NEW, **changes})
    assert response.status_code == 201, response.text
    return response.json()


def test_user_crud(app, admin):
    user = create(admin)
    uuid.UUID(user["id"])
    assert user["must_change_password"] is True
    assert "hash" not in str(user) and TEMP not in str(user)
    url = f"/api/users/{user['id']}"
    body = {"username": "lee.p", "first_name": "Lee", "last_name": "P", "role": "admin"}
    assert admin.put(url, json=body).json()["role"] == "admin"
    assert admin.get(url).json()["username"] == "lee.p"
    assert [u["username"] for u in admin.get("/api/users").json()] == ["admin", "lee.p"]
    session = log_in(app, "lee.p", TEMP)
    assert admin.delete(url).status_code == 204
    assert session.get("/api/auth/me").status_code == 401
    assert admin.get(url).status_code == 404
    assert admin.put(url, json=body).status_code == 404
    assert admin.delete(url).status_code == 404


def test_new_user_must_change_the_temporary_password(app, admin):
    create(admin)
    lee = log_in(app, "lee", TEMP)
    assert lee.get("/api/items").status_code == 403
    changed = lee.post(
        "/api/auth/change-password",
        json={"current_password": TEMP, "new_password": "my-own-password"},
    )
    assert changed.json()["must_change_password"] is False
    assert lee.get("/api/items").status_code == 200


def test_reset_password(app, admin, specialist):
    user_id = specialist.get("/api/auth/me").json()["id"]
    url = f"/api/users/{user_id}/reset-password"
    assert admin.post(url, json={"temporary_password": "short"}).status_code == 422
    assert admin.post(url, json={"temporary_password": TEMP}).status_code == 204
    assert specialist.get("/api/auth/me").status_code == 401
    old = TestClient(app, base_url="http://localhost").post(
        "/api/auth/login", json={"username": "sam", "password": "specialist-password"}
    )
    assert old.status_code == 401
    sam = log_in(app, "sam", TEMP)
    assert sam.get("/api/auth/me").json()["must_change_password"] is True
    missing = f"/api/users/{uuid.uuid4()}/reset-password"
    assert admin.post(missing, json={"temporary_password": TEMP}).status_code == 404


def test_last_admin_is_protected(app, admin):
    me = admin.get("/api/auth/me").json()
    url = f"/api/users/{me['id']}"
    demoted = {
        "username": ADMIN[0], "first_name": "A", "last_name": "B", "role": "inventory_specialist",
    }
    refused = admin.delete(url)
    assert refused.status_code == 409
    assert refused.json()["error"] == "The last admin can't be deleted."
    assert admin.put(url, json=demoted).status_code == 409
    assert admin.get(url).json()["role"] == "admin"
    create(admin, role="admin")
    assert admin.put(url, json=demoted).status_code == 200
    assert admin.get("/api/users").status_code == 403


@pytest.mark.parametrize(
    "changes",
    [
        {"username": "a"}, {"username": "has space"}, {"username": "<b>bold</b>"},
        {"first_name": " "}, {"last_name": ""}, {"role": "owner"},
        {"temporary_password": "short"},
    ],
)
def test_bad_users_are_refused(admin, changes):
    response = admin.post("/api/users", json={**NEW, **changes})
    assert response.status_code == 422
    assert TEMP not in response.text
    assert len(admin.get("/api/users").json()) == 1


def test_username_must_be_unique(admin):
    user = create(admin)
    assert admin.post("/api/users", json={**NEW, "username": "LEE"}).status_code == 409
    body = {"username": "Admin", "first_name": "L", "last_name": "P", "role": "admin"}
    assert admin.put(f"/api/users/{user['id']}", json=body).status_code == 409


def test_profile_picture(admin, settings):
    user = create(admin)
    url = f"/api/users/{user['id']}/image"
    shown = upload(admin, url, "me.jpg", JPG).json()["image_url"]
    assert admin.get(shown).content == JPG
    assert upload(admin, url, "me.png", b"nope").status_code == 400
    assert admin.get(shown).content == JPG
    assert admin.delete(url).status_code == 204
    assert admin.get(url).status_code == 404
    upload(admin, url, "me.png", PNG)
    admin.delete(f"/api/users/{user['id']}")
    assert list((settings.data_dir / "uploads").iterdir()) == []
