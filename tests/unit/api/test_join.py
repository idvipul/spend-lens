"""Asking to join: the owner gets one email per request, and the form gives nothing away."""

import pytest

pytest.importorskip("fastapi", reason="install the api extra")

from fastapi.testclient import TestClient  # noqa: E402

from spendlens.api.app import create_app  # noqa: E402
from spendlens.api.join import REQUESTS_PER_DAY, clean_name  # noqa: E402
from spendlens.api.settings import Settings  # noqa: E402

SECRET = "s" * 40


class Inbox:
    """Keeps the requests the app would have emailed to the owner."""

    def __init__(self):
        self.sent = []

    def __call__(self, connection, sender, owner, email, name):
        self.sent.append((owner, email, name))


def make_api(tmp_path, inbox, contact="owner@example.com"):
    settings = Settings(
        data_dir=tmp_path,
        allowed_emails={"me@gmail.com": "vipul"},
        session_secret=SECRET,
        email_connection="fake",
        email_sender="DoNotReply@example.azurecomm.net",
        access_contact=contact,
    )
    return TestClient(create_app(settings, make_client=lambda: object(), send_join=inbox))


@pytest.fixture
def inbox():
    return Inbox()


@pytest.fixture
def api(tmp_path, inbox):
    return make_api(tmp_path, inbox)


def test_a_request_reaches_the_owner_once_a_day(api, inbox):
    body = {"email": "Asha@Example.com", "name": "Asha Rao"}
    assert api.post("/auth/join", json=body).status_code == 202
    assert api.post("/auth/join", json=body).status_code == 202
    assert inbox.sent == [("owner@example.com", "asha@example.com", "Asha Rao")]


def test_someone_already_on_the_list_gets_the_same_answer_and_no_email(api, inbox):
    response = api.post("/auth/join", json={"email": "me@gmail.com"})
    assert response.status_code == 202
    assert response.json() == {"sent": True}
    assert inbox.sent == []


def test_requests_stop_after_the_days_limit(api, inbox):
    for n in range(REQUESTS_PER_DAY + 3):
        api.post("/auth/join", json={"email": f"person{n}@example.com"})
    assert len(inbox.sent) == REQUESTS_PER_DAY


def test_a_bad_email_is_refused(api, inbox):
    assert api.post("/auth/join", json={"email": "not an email"}).status_code == 422
    assert inbox.sent == []


def test_without_an_owner_email_asking_to_join_is_off(tmp_path, inbox):
    api = make_api(tmp_path, inbox, contact="")
    assert api.get("/auth/options").json()["join"] is False
    assert api.post("/auth/join", json={"email": "asha@example.com"}).status_code == 404


def test_names_are_kept_plain_and_short():
    assert clean_name("  Asha   <b>Rao</b>\n") == "Asha bRaob"
    assert clean_name("x" * 100) == "x" * 60
