import uuid

import pytest
from fastapi.testclient import TestClient

from server import security
from server.app import create_app
from server.config import Settings

ADMIN = ("admin", "correct-horse-battery")

REAL_SCRYPT_COST = security._N


@pytest.fixture(autouse=True)
def fast_hashing(monkeypatch):
    """Cheap hashing keeps the suite quick. test_login checks the real cost."""
    monkeypatch.setattr(security, "_N", 2**4)


@pytest.fixture
def settings(tmp_path):
    return Settings(data_dir=tmp_path, admin_username=ADMIN[0], admin_password=ADMIN[1])


@pytest.fixture
def app(settings):
    return create_app(settings)


@pytest.fixture
def client(app):
    """A visitor who hasn't logged in."""
    return TestClient(app, base_url="http://localhost", raise_server_exceptions=False)


def log_in(app, username, password):
    # Return a 500 as a response, as a browser sees it, instead of raising.
    session = TestClient(app, base_url="http://localhost", raise_server_exceptions=False)
    response = session.post(
        "/api/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200, response.text
    return session


@pytest.fixture
def admin(app):
    return log_in(app, *ADMIN)


@pytest.fixture
def specialist(app):
    """A signed-in inventory specialist, added straight to the database."""
    db = app.state.open_db()
    db.execute(
        """INSERT INTO users (id, username, first_name, last_name, role_id,
                              password_hash, must_change_password)
           SELECT ?, 'sam', 'Sam', 'Stock', id, ?, 0 FROM roles
           WHERE name = 'inventory_specialist'""",
        (str(uuid.uuid4()), security.hash_password("specialist-password")),
    )
    db.close()
    return log_in(app, "sam", "specialist-password")


@pytest.fixture(params=["admin", "specialist"])
def either_role(request):
    return request.getfixturevalue(request.param)


def add_vendor(session, **changes):
    response = session.post("/api/vendors", json={"name": "Acme", **changes})
    assert response.status_code == 201, response.text
    return response.json()


def item_body(vendor_id, **changes):
    return {
        "name": "Paper cups", "type": "Packaging", "vendor_id": vendor_id,
        "qty": 10, "unit": "box", "reorder_at": 4, **changes,
    }


def add_item(session, vendor_id, **changes):
    response = session.post("/api/items", json=item_body(vendor_id, **changes))
    assert response.status_code == 201, response.text
    return response.json()
