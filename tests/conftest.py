import pytest
from fastapi.testclient import TestClient

from server.app import create_app
from server.config import Settings

ADMIN = ("admin", "correct-horse-battery")


@pytest.fixture
def settings(tmp_path):
    return Settings(data_dir=tmp_path, admin_username=ADMIN[0], admin_password=ADMIN[1])


@pytest.fixture
def app(settings):
    return create_app(settings)


@pytest.fixture
def client(app):
    """A visitor who hasn't logged in."""
    return TestClient(app, base_url="http://localhost")


def log_in(app, username, password):
    session = TestClient(app, base_url="http://localhost")
    response = session.post(
        "/api/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200, response.text
    return session


@pytest.fixture
def admin(app):
    return log_in(app, *ADMIN)
