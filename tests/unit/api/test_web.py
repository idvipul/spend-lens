"""The web app is served by the API itself, with headers that keep the page locked down."""

import pytest

pytest.importorskip("fastapi", reason="install the api extra")

from fastapi.testclient import TestClient  # noqa: E402

from spendlens.api.app import create_app  # noqa: E402
from spendlens.api.settings import Settings  # noqa: E402


@pytest.fixture
def web(tmp_path):
    settings = Settings(data_dir=tmp_path, access_keys={"vipul-key-0123456789": "vipul"}, docs=True)
    return TestClient(create_app(settings, make_client=lambda: object()))


def test_the_home_page_is_the_web_app(web):
    response = web.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "SpendLens" in response.text


@pytest.mark.parametrize(
    ("path", "kind"),
    [
        ("/app.js", "javascript"),
        ("/styles.css", "text/css"),
        ("/manifest.webmanifest", "manifest"),
        ("/icon.svg", "image/svg+xml"),
        ("/apple-touch-icon.png", "image/png"),
    ],
)
def test_the_page_files_are_served(web, path, kind):
    response = web.get(path)
    assert response.status_code == 200
    assert kind in response.headers["content-type"]


def test_the_page_may_only_load_its_own_files(web):
    headers = web.get("/").headers
    assert "default-src 'self'" in headers["content-security-policy"]
    assert headers["x-content-type-options"] == "nosniff"


def test_the_page_asks_browsers_to_stay_on_https(web):
    headers = web.get("/").headers
    assert headers["strict-transport-security"] == "max-age=31536000"
    assert "geolocation=()" in headers["permissions-policy"]
    assert headers["cross-origin-opener-policy"] == "same-origin-allow-popups"
    assert headers["referrer-policy"] == "strict-origin-when-cross-origin"


def test_the_api_docs_keep_working(web):
    response = web.get("/docs")
    assert response.status_code == 200
    assert "content-security-policy" not in response.headers


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_the_api_docs_are_off_unless_asked_for(tmp_path, path):
    settings = Settings(data_dir=tmp_path, access_keys={"vipul-key-0123456789": "vipul"})
    web = TestClient(create_app(settings, make_client=lambda: object()))
    assert web.get(path).status_code == 404


def test_the_api_routes_still_come_first(web):
    assert web.get("/health").json()["status"] == "ok"
    assert web.get("/spend/monthly").status_code == 401


def test_browsers_check_for_a_new_page_after_an_update(web):
    for path in ("/", "/app.js", "/styles.css"):
        assert web.get(path).headers["cache-control"] == "no-cache"


def test_the_privacy_policy_needs_no_key(web):
    response = web.get("/privacy")
    assert response.status_code == 200
    assert "Privacy policy" in response.text
    assert "the person who invited you" in response.text
    assert "default-src 'self'" in response.headers["content-security-policy"]


def test_the_privacy_policy_names_the_owner_to_write_to(tmp_path):
    settings = Settings(data_dir=tmp_path, access_contact="owner@example.com")
    web = TestClient(create_app(settings, make_client=lambda: object()))
    assert "owner@example.com" in web.get("/privacy").text
    assert "{{contact}}" not in web.get("/privacy").text
