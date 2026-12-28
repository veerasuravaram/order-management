import sqlite3
from dataclasses import replace

import pytest

from server import security
from server.app import create_app
from server.config import ConfigError, Settings, load_env_file

from .conftest import ADMIN, REAL_SCRYPT_COST, log_in

NEW = "a-brand-new-password"


def test_login_me_logout(client):
    assert client.get("/api/auth/me").status_code == 401
    response = client.post("/api/auth/login", json={"username": ADMIN[0], "password": ADMIN[1]})
    assert response.status_code == 200
    assert response.json()["role"] == "admin"
    assert "password" not in response.text.replace("must_change_password", "")
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie
    token = client.cookies["session"]
    assert client.get("/api/auth/me").json()["username"] == ADMIN[0]
    assert client.post("/api/auth/logout").status_code == 204
    # The old token is dead on the server, not only cleared in the browser.
    assert client.get("/api/auth/me", headers={"Cookie": f"session={token}"}).status_code == 401


def test_username_ignores_case(client):
    body = {"username": "ADMIN", "password": ADMIN[1]}
    assert client.post("/api/auth/login", json=body).status_code == 200


@pytest.mark.parametrize("username,password", [(ADMIN[0], "wrong"), ("nobody", ADMIN[1])])
def test_bad_login_gives_one_message(client, username, password):
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 401
    assert response.json() == {"error": "Wrong username or password."}
    assert "set-cookie" not in response.headers


def test_validation_errors_never_echo_the_password(client):
    response = client.post("/api/auth/login", json={"username": "", "password": "s3cret-value"})
    assert response.status_code == 422
    assert "s3cret-value" not in response.text


def test_broken_unicode_is_a_client_error(client):
    raw = b'{"username": "admin", "password": "\\ud800"}'
    response = client.post(
        "/api/auth/login", content=raw, headers={"Content-Type": "application/json"}
    )
    assert 400 <= response.status_code < 500


def test_only_hashes_are_stored(admin, settings):
    token = admin.cookies["session"]
    con = sqlite3.connect(settings.data_dir / "app.db")
    dump = "\n".join(con.iterdump())
    con.close()
    assert "scrypt$" in dump
    assert ADMIN[1] not in dump and token not in dump


def test_expired_session_is_refused(app, admin):
    db = app.state.open_db()
    db.execute("UPDATE sessions SET expires_at = 1")
    db.close()
    assert admin.get("/api/auth/me").status_code == 401


def test_change_password(app, admin):
    other_device = log_in(app, *ADMIN)
    change = lambda old, new: admin.post(
        "/api/auth/change-password", json={"current_password": old, "new_password": new}
    )
    assert change("wrong", NEW).status_code == 400
    assert change(ADMIN[1], ADMIN[1]).status_code == 400
    assert change(ADMIN[1], "short").status_code == 422
    assert change(ADMIN[1], NEW).status_code == 200
    assert admin.get("/api/auth/me").status_code == 200
    assert other_device.get("/api/auth/me").status_code == 401
    log_in(app, ADMIN[0], NEW)


def test_first_admin_is_required(settings):
    with pytest.raises(ConfigError, match="ADMIN_USERNAME and ADMIN_PASSWORD"):
        create_app(replace(settings, admin_password=""))
    with pytest.raises(ConfigError, match="12 to 200"):
        create_app(replace(settings, admin_password="short"))


def test_restart_keeps_the_existing_admin(app, settings):
    again = create_app(replace(settings, admin_username="", admin_password=""))
    log_in(again, *ADMIN)


def test_cross_site_and_unknown_hosts_are_blocked(client):
    body = {"username": ADMIN[0], "password": ADMIN[1]}
    evil = client.post("/api/auth/login", json=body, headers={"Origin": "http://evil.test"})
    assert evil.status_code == 403
    same = client.post("/api/auth/login", json=body, headers={"Origin": "http://localhost"})
    assert same.status_code == 200
    assert client.get("/", headers={"Host": "evil.test"}).status_code == 400


def test_oversized_body_is_refused(client):
    big = b"x" * (3 * 1024 * 1024 + 1)
    assert client.post("/api/auth/login", content=big).status_code == 413
    # No Content-Length: the limit still applies while reading.
    assert client.post("/api/auth/login", content=iter([big])).status_code == 413


def test_hashes_are_salted_and_slow(monkeypatch):
    monkeypatch.setattr(security, "_N", REAL_SCRYPT_COST)
    assert REAL_SCRYPT_COST >= 2**15
    first, second = security.hash_password(NEW), security.hash_password(NEW)
    assert first != second
    assert security.verify_password(NEW, first) and not security.verify_password("no", first)


def test_env_file(tmp_path, monkeypatch):
    for key in ("OMS_A", "OMS_B", "OMS_C", "OMS_D"):
        monkeypatch.setenv(key, "x")
        monkeypatch.delenv(key)
    monkeypatch.setenv("OMS_B", "from-shell")
    file = tmp_path / ".env"
    file.write_text("# note\nOMS_A='pa$$word=1'\nOMS_B=from-file\nOMS_C=\nOMS_D=a%20b==\n")
    load_env_file(file)
    import os

    assert os.environ["OMS_A"] == "pa$$word=1"
    assert os.environ["OMS_B"] == "from-shell"
    assert "OMS_C" not in os.environ
    assert os.environ["OMS_D"] == "a%20b=="


def test_settings_hide_the_password(settings):
    assert ADMIN[1] not in repr(settings)


def test_bad_port(monkeypatch):
    monkeypatch.setenv("PORT", "abc")
    with pytest.raises(ConfigError):
        Settings.from_env()
