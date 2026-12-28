import pytest


@pytest.mark.parametrize(
    "path", ["/", "/dashboard", "/items", "/vendors", "/users", "/change-password"]
)
def test_pages_load(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert '<div id="app">' in response.text
    assert "default-src 'self'" in response.headers["content-security-policy"]


def test_only_listed_assets_are_served(client):
    assert client.get("/static/styles.css").status_code == 200
    assert client.get("/static/..%2findex.html").status_code == 404
    assert client.get("/static/app.db").status_code == 404
