"""Signing in with Google or an email code, with fakes for Google and for sending email."""

import pytest

pytest.importorskip("fastapi", reason="install the api extra")

from fastapi.testclient import TestClient  # noqa: E402

from spendlens.api.app import create_app  # noqa: E402
from spendlens.api.auth import Codes, session_user, sign_session  # noqa: E402
from spendlens.api.settings import Settings, parse_allowed_emails  # noqa: E402

SECRET = "s" * 40
VIPUL = "vipul-key-0123456789"  # Key


class Outbox:
    """Keeps the codes the app would have emailed."""

    def __init__(self):
        self.sent = []

    def __call__(self, connection, sender, email, code):
        self.sent.append((email, code))


def fake_google(credential, client_id):
    """A credential "good:<email>" stands for a sign-in Google confirmed."""
    return credential.removeprefix("good:") if credential.startswith("good:") else None


@pytest.fixture
def outbox():
    return Outbox()


@pytest.fixture
def api(tmp_path, outbox):
    settings = Settings(
        data_dir=tmp_path,
        access_keys={VIPUL: "vipul"},
        allowed_emails={"me@gmail.com": "vipul", "friend@example.com": "friend"},
        session_secret=SECRET,
        google_client_id="client-123.apps.googleusercontent.com",
        email_connection="fake",
        email_sender="DoNotReply@example.azurecomm.net",
        access_contact="owner@example.com",
    )
    app = create_app(settings, make_client=lambda: object(), google=fake_google, send_email=outbox)
    return TestClient(app)


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_the_page_learns_which_ways_to_sign_in(api):
    assert api.get("/auth/options").json() == {
        "google_client_id": "client-123.apps.googleusercontent.com",
        "apple": False,
        "email": True,
        "join": True,
    }


def test_google_sign_in_gives_a_session_for_the_allowed_user(api):
    response = api.post("/auth/google", json={"credential": "good:me@gmail.com"})
    assert response.status_code == 200
    token = response.json()["token"]
    assert api.get("/me", headers=bearer(token)).json() == {
        "user": "vipul",
        "email": "me@gmail.com",
    }
    assert api.get("/receipts", headers=bearer(token)).status_code == 200


def test_a_google_account_not_on_the_list_is_turned_away(api):
    response = api.post("/auth/google", json={"credential": "good:stranger@gmail.com"})
    assert response.status_code == 403


def test_a_google_credential_google_rejects_is_turned_away(api):
    assert api.post("/auth/google", json={"credential": "forged"}).status_code == 401


def test_an_email_code_signs_in_once(api, outbox):
    assert api.post("/auth/email/start", json={"email": " Friend@Example.com "}).status_code == 202
    [(email, code)] = outbox.sent
    assert email == "friend@example.com" and len(code) == 6

    response = api.post("/auth/email/verify", json={"email": "friend@example.com", "code": code})
    assert response.status_code == 200
    assert response.json()["user"] == "friend"
    again = api.post("/auth/email/verify", json={"email": "friend@example.com", "code": code})
    assert again.status_code == 401  # a code works only once


def test_an_address_not_on_the_list_gets_the_same_answer_but_no_email(api, outbox):
    response = api.post("/auth/email/start", json={"email": "stranger@example.com"})
    assert response.status_code == 202
    assert outbox.sent == []


def test_a_wrong_code_is_refused_and_five_wrong_tries_end_the_code(api, outbox):
    api.post("/auth/email/start", json={"email": "me@gmail.com"})
    [(_, code)] = outbox.sent
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        response = api.post("/auth/email/verify", json={"email": "me@gmail.com", "code": wrong})
        assert response.status_code == 401
    response = api.post("/auth/email/verify", json={"email": "me@gmail.com", "code": code})
    assert response.status_code == 401


def test_only_one_code_a_minute_is_sent(api, outbox):
    api.post("/auth/email/start", json={"email": "me@gmail.com"})
    api.post("/auth/email/start", json={"email": "me@gmail.com"})
    assert len(outbox.sent) == 1


def test_a_code_runs_out_after_ten_minutes(tmp_path):
    codes = Codes(tmp_path, SECRET)
    code = codes.new_code("me@gmail.com", now=1_000)
    assert not codes.check("me@gmail.com", code, now=1_000 + 601)


def test_only_a_hash_of_the_code_is_kept(tmp_path):
    codes = Codes(tmp_path, SECRET)
    code = codes.new_code("me@gmail.com", now=1_000)
    [saved] = tmp_path.glob("*.json")
    assert code not in saved.read_text()
    assert "me@gmail.com" not in saved.name


def test_a_session_token_is_signed_and_runs_out():
    token = sign_session("vipul", SECRET, now=1_000)
    assert session_user(token, SECRET, now=1_000) == "vipul"
    assert session_user(token, "another-secret-" * 3, now=1_000) is None
    assert session_user(token.replace("vipul", "admin"), SECRET, now=1_000) is None
    assert session_user(token, SECRET, now=1_000 + 31 * 86400) is None


def test_a_session_stops_working_once_the_email_is_off_the_list(tmp_path, outbox):
    token = sign_session("friend", SECRET)
    settings = Settings(
        data_dir=tmp_path, allowed_emails={"me@gmail.com": "vipul"}, session_secret=SECRET
    )
    api = TestClient(create_app(settings, make_client=lambda: object(), send_email=outbox))
    assert api.get("/receipts", headers=bearer(token)).status_code == 401


def test_access_keys_still_work(api):
    assert api.get("/me", headers=bearer(VIPUL)).json()["user"] == "vipul"


def test_without_a_session_secret_there_is_no_sign_in(tmp_path):
    settings = Settings(data_dir=tmp_path, access_keys={VIPUL: "vipul"})
    api = TestClient(create_app(settings, make_client=lambda: object()))
    options = api.get("/auth/options").json()
    assert options == {"google_client_id": "", "apple": False, "email": False, "join": False}
    assert api.post("/auth/google", json={"credential": "good:me@gmail.com"}).status_code == 404


def test_allowed_emails_are_read_from_one_line():
    allowed = parse_allowed_emails("Me@Gmail.com=vipul, friend@example.com")
    assert allowed["me@gmail.com"] == "vipul"
    assert allowed["friend@example.com"].startswith("u_")
    with pytest.raises(ValueError):
        parse_allowed_emails("me@gmail.com=../etc")
