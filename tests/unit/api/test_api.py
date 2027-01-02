"""The web API, with a fake receipt reader so no AI call is made."""

import pytest

pytest.importorskip("fastapi", reason="install the api extra")

from fastapi.testclient import TestClient  # noqa: E402

from spendlens.api.app import create_app  # noqa: E402
from spendlens.api.settings import Settings  # noqa: E402
from spendlens.extract.receipt import Reading, Receipt, UnreadableReceipt  # noqa: E402

VIPUL = "vipul-key-0123456789"
DEMO = "demo-key-0123456789x"


def receipt(
    total="330.00", date="2026-12-05", merchant="Green Basket Stores", channel="store"
) -> Receipt:
    return Receipt.model_validate(
        {
            "merchant": merchant,
            "channel": channel,
            "purchase_date": date,
            "currency": "INR",
            "lines": [
                {
                    "name": "Toned milk 500 ml",
                    "quantity": "2",
                    "unit_price": "28.00",
                    "line_total": "56.00",
                },
                {
                    "name": "Paneer 200 g",
                    "quantity": "2",
                    "unit_price": "89.50",
                    "line_total": "179.00",
                },
                {
                    "name": "Atta 1 kg",
                    "quantity": "1",
                    "unit_price": "110.00",
                    "line_total": "110.00",
                },
            ],
            "fees": [],
            "discount": "15.50",
            "taxes": "0",
            "round_off": "0.50",
            "total": total,
        }
    )


class FakeReader:
    """Answers each read with the next queued receipt, or raises the queued error."""

    def __init__(self):
        self.answers, self.calls = [], 0

    def __call__(self, client, path, *, model, effort):
        self.calls += 1
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return Reading(answer, input_tokens=1000, output_tokens=200)


@pytest.fixture
def reader():
    return FakeReader()


@pytest.fixture
def settings(tmp_path):
    return Settings(
        data_dir=tmp_path / "app", access_keys={VIPUL: "vipul", DEMO: "demo"}, daily_uploads=3
    )


@pytest.fixture
def api(settings, reader):
    app = create_app(settings, make_client=lambda: object(), read=reader)
    return TestClient(app)


JPEG = b"\xff\xd8\xff"  # how every jpg file starts


def send(api, content=b"photo-1", key=VIPUL, name="receipt.jpg", real=True):
    """Upload a file. Its bytes start like a real jpg unless real is False."""
    data = JPEG + content if content and real else content
    return api.post(
        "/receipts",
        headers={"Authorization": f"Bearer {key}"},
        files={"file": (name, data, "image/jpeg")},
    )


def test_health_needs_no_key(api):
    response = api.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong-key-0123456789"}])
def test_every_other_route_needs_a_valid_key(api, headers):
    for path in ("/receipts", "/spend/monthly"):
        assert api.get(path, headers=headers).status_code == 401


def test_a_receipt_that_adds_up_is_saved_and_returned(api, reader, settings):
    reader.answers.append(receipt())
    response = send(api)

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "landed"
    assert body["receipt"]["merchant"] == "Green Basket Stores"
    assert body["receipt"]["total"] == "330.00"
    assert len(list((settings.landing_dir / "receipts").glob("*.jsonl"))) == 1
    assert len(list((settings.uploads_dir / "vipul").iterdir())) == 1


def test_the_same_file_is_read_once(api, reader):
    reader.answers.append(receipt())
    assert send(api).status_code == 201
    again = send(api)
    assert again.status_code == 200
    assert again.json()["status"] == "skipped"
    assert reader.calls == 1


def test_a_receipt_that_does_not_add_up_is_refused(api, reader, settings):
    reader.answers.append(receipt(total="999.00"))
    response = send(api)
    assert response.status_code == 422
    assert "doesn't add up" in response.json()["detail"]
    assert not (settings.landing_dir / "receipts").exists()


def test_a_refused_receipt_still_counts_when_sent_again(api, reader):
    reader.answers += [receipt(total="999.00") for _ in range(3)]
    for _ in range(3):
        assert send(api).status_code == 422
    assert send(api).status_code == 429  # 3 paid reads today, so the limit is reached
    assert reader.calls == 3


def test_usage_says_how_many_reads_are_left_today(api, reader):
    reader.answers.append(receipt())
    send(api)
    send(api)  # the same file again is free
    usage = api.get("/usage", headers={"Authorization": f"Bearer {VIPUL}"}).json()
    assert usage == {"used": 1, "limit": 3, "left": 2}


def test_an_unreadable_file_is_refused(api, reader):
    reader.answers.append(UnreadableReceipt("no usable answer from the model: refusal"))
    assert send(api).status_code == 422


def test_wrong_file_types_and_empty_files_are_refused(api, reader):
    assert send(api, name="notes.txt").status_code == 415
    assert send(api, content=b"").status_code == 400
    assert reader.calls == 0


def test_a_file_that_is_not_what_its_name_says_is_refused(api, reader):
    response = send(api, content=b"<html>not a photo</html>", real=False)
    assert response.status_code == 415
    assert reader.calls == 0  # turned away before any AI call


@pytest.mark.parametrize(
    ("name", "start"),
    [
        ("bill.pdf", b"%PDF-1.7"),
        ("bill.png", b"\x89PNG\r\n\x1a\n"),
        ("bill.webp", b"RIFF\x10\x00\x00\x00WEBPVP8 "),
    ],
)
def test_real_pdf_png_and_webp_files_are_read(api, reader, name, start):
    reader.answers.append(receipt())
    assert send(api, content=start + b"rest", name=name, real=False).status_code == 201


def test_a_limit_for_all_users_together_caps_the_ai_bill(settings, reader):
    capped = Settings(
        data_dir=settings.data_dir,
        access_keys=settings.access_keys,
        daily_uploads=3,
        daily_uploads_total=2,
    )
    api = TestClient(create_app(capped, make_client=lambda: object(), read=reader))
    reader.answers += [receipt(date="2026-12-01"), receipt(date="2026-12-02")]
    assert send(api, content=b"mine").status_code == 201
    assert send(api, content=b"theirs", key=DEMO).status_code == 201
    response = send(api, content=b"one-more")
    assert response.status_code == 429
    assert reader.calls == 2


def test_the_daily_limit_stops_new_uploads(api, reader):
    for number in range(3):
        reader.answers.append(receipt(date=f"2026-12-0{number + 1}"))
        assert send(api, content=f"photo-{number}".encode()).status_code == 201
    assert send(api, content=b"photo-4").status_code == 429
    assert reader.calls == 3


def test_reports_add_up_one_users_receipts_by_month(api, reader):
    reader.answers += [receipt(date="2026-11-20"), receipt(date="2026-12-05")]
    reader.answers.append(receipt(date="2026-12-07", merchant="Fresh Mart"))
    for number in range(3):
        send(api, content=f"photo-{number}".encode())
    reader.answers.append(receipt())
    send(api, content=b"someone-else", key=DEMO)

    months = api.get("/spend/monthly", headers={"Authorization": f"Bearer {VIPUL}"}).json()
    assert months["months"] == [
        {
            "month": "2026-12",
            "orders": 2,
            "items": "690.00",
            "fees": "0.00",
            "taxes": "0.00",
            "discounts": "31.00",
            "total": "660.00",
        },
        {
            "month": "2026-11",
            "orders": 1,
            "items": "345.00",
            "fees": "0.00",
            "taxes": "0.00",
            "discounts": "15.50",
            "total": "330.00",
        },
    ]
    receipts = api.get("/receipts", headers={"Authorization": f"Bearer {VIPUL}"}).json()
    assert [r["date"] for r in receipts["receipts"]] == ["2026-12-07", "2026-12-05", "2026-11-20"]


def test_spend_by_kind_splits_each_month_biggest_first(api, reader):
    reader.answers.append(receipt(date="2026-12-05"))
    reader.answers.append(receipt(date="2026-12-07", merchant="Fresh Mart"))
    reader.answers.append(receipt(date="2026-11-20", merchant="City Power", channel="bill"))
    for number in range(3):
        send(api, content=f"photo-{number}".encode())

    kinds = api.get("/spend/by-kind", headers={"Authorization": f"Bearer {VIPUL}"}).json()
    assert kinds["kinds"] == [
        {"month": "2026-12", "kind": "store", "orders": 2, "total": "660.00"},
        {"month": "2026-11", "kind": "bill", "orders": 1, "total": "330.00"},
    ]


def test_a_receipt_that_fits_no_kind_counts_as_other(api, reader):
    reader.answers.append(receipt(merchant="Sunrise School", channel="other"))
    assert send(api).status_code == 201

    kinds = api.get("/spend/by-kind", headers={"Authorization": f"Bearer {VIPUL}"}).json()
    assert kinds["kinds"] == [{"month": "2026-12", "kind": "other", "orders": 1, "total": "330.00"}]


def test_spend_by_kind_needs_a_key(api):
    assert api.get("/spend/by-kind").status_code == 401


def test_an_ai_outage_asks_to_try_again(api, reader):
    anthropic = pytest.importorskip("anthropic", reason="install the ai extra")
    import httpx2

    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    reader.answers.append(anthropic.APIConnectionError(request=request))
    assert send(api).status_code == 502


def auth(key=VIPUL):
    return {"Authorization": f"Bearer {key}"}


def test_a_receipt_can_be_moved_to_another_kind(api, reader):
    reader.answers.append(receipt(merchant="Spice Route Kitchen"))
    receipt_id = send(api).json()["receipt"]["receipt_id"]

    response = api.patch(f"/receipts/{receipt_id}", headers=auth(), json={"kind": "restaurant"})
    assert response.status_code == 200
    assert response.json()["receipt"]["channel"] == "restaurant"
    kinds = api.get("/spend/by-kind", headers=auth()).json()["kinds"]
    assert [kind["kind"] for kind in kinds] == ["restaurant"]
    assert reader.calls == 1  # no second read


def test_an_unknown_kind_is_refused(api, reader):
    reader.answers.append(receipt())
    receipt_id = send(api).json()["receipt"]["receipt_id"]
    response = api.patch(f"/receipts/{receipt_id}", headers=auth(), json={"kind": "holiday"})
    assert response.status_code == 422


def test_a_deleted_receipt_is_gone_with_its_photo(api, reader, settings):
    reader.answers.append(receipt())
    receipt_id = send(api).json()["receipt"]["receipt_id"]
    api.patch(f"/receipts/{receipt_id}", headers=auth(), json={"kind": "other"})

    assert api.delete(f"/receipts/{receipt_id}", headers=auth()).status_code == 204
    assert api.get("/receipts", headers=auth()).json() == {"receipts": []}
    assert list((settings.uploads_dir / "vipul").iterdir()) == []
    assert (settings.edits_dir / "vipul.json").read_text().count(receipt_id) == 0


def test_a_delete_does_not_give_a_read_back(api, reader):
    reader.answers += [receipt(date=f"2026-12-0{day}") for day in (1, 2, 3)]
    for number in range(3):
        receipt_id = send(api, content=f"photo-{number}".encode()).json()["receipt"]["receipt_id"]
    api.delete(f"/receipts/{receipt_id}", headers=auth())
    assert send(api, content=b"photo-new").status_code == 429


def test_nobody_can_change_or_delete_someone_elses_receipt(api, reader):
    reader.answers.append(receipt())
    receipt_id = send(api).json()["receipt"]["receipt_id"]
    other = auth(DEMO)
    assert api.delete(f"/receipts/{receipt_id}", headers=other).status_code == 404
    assert (
        api.patch(f"/receipts/{receipt_id}", headers=other, json={"kind": "bill"}).status_code
        == 404
    )
    assert len(api.get("/receipts", headers=auth()).json()["receipts"]) == 1


@pytest.mark.parametrize("receipt_id", ["rcpt_123", "..%2F..%2Fsecret", "rcpt_" + "z" * 24])
def test_a_receipt_id_that_is_not_one_is_refused(api, receipt_id):
    # 404 from the check, or 405 when the path no longer matches the route at all
    assert api.delete(f"/receipts/{receipt_id}", headers=auth()).status_code in (404, 405)


def test_receipts_download_as_csv(api, reader):
    reader.answers.append(receipt(date="2026-12-05"))
    reader.answers.append(receipt(date="2026-11-20", merchant="=HYPERLINK(evil)"))
    send(api, content=b"one")
    send(api, content=b"two")

    response = api.get("/receipts.csv", headers=auth())
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    rows = response.text.splitlines()
    assert rows[0] == "Date,Merchant,Kind,Items,Fees,Taxes,Discount,Total"
    assert rows[1] == "2026-12-05,Green Basket Stores,store,345.00,0.00,0.00,15.50,330.00"
    assert rows[2].startswith("2026-11-20,'=HYPERLINK(evil),")  # shown as text, never run


def test_the_csv_needs_a_key(api):
    assert api.get("/receipts.csv").status_code == 401


def test_a_monthly_budget_shows_this_months_spend(api, reader):
    from datetime import datetime

    from spendlens.extract.land import INDIA

    today = datetime.now(INDIA).date().isoformat()
    assert api.get("/budget", headers=auth()).json()["monthly"] is None

    reader.answers.append(receipt(date=today))
    send(api)
    response = api.put("/budget", headers=auth(), json={"monthly": "400"})
    assert response.status_code == 200
    body = response.json()
    assert body["monthly"] == "400.00"
    assert body["spent"] == "330.00"
    assert body["left"] == "70.00"
    assert body["state"] == "near"  # 330 is 82% of 400

    body = api.delete("/budget", headers=auth()).json()
    assert body["monthly"] is None


@pytest.mark.parametrize("monthly", ["0", "-5", "abc", "100000000", "10.123"])
def test_a_budget_that_isnt_a_sensible_amount_is_refused(api, monthly):
    assert api.put("/budget", headers=auth(), json={"monthly": monthly}).status_code == 422


def test_each_person_has_their_own_budget(api):
    api.put("/budget", headers=auth(), json={"monthly": "5000"})
    assert api.get("/budget", headers=auth(DEMO)).json()["monthly"] is None


class Notices:
    """Keeps the emails the app would have sent the owner about a deleted account."""

    def __init__(self, fail=False):
        self.sent, self.fail = [], fail

    def __call__(self, connection, sender, owner, user, email):
        if self.fail:
            raise RuntimeError("email is down")
        self.sent.append((owner, user, email))


def test_deleting_an_account_removes_all_its_data(api, reader, settings):
    reader.answers += [receipt(date="2026-12-05"), receipt(total="999.00")]
    receipt_id = send(api, content=b"good").json()["receipt"]["receipt_id"]
    assert send(api, content=b"bad").status_code == 422
    api.patch(f"/receipts/{receipt_id}", headers=auth(), json={"kind": "bill"})
    api.put("/budget", headers=auth(), json={"monthly": "5000"})

    response = api.delete("/me", headers=auth())

    assert response.status_code == 200
    assert response.json() == {"deleted": 1}
    assert api.get("/receipts", headers=auth()).json() == {"receipts": []}
    assert api.get("/budget", headers=auth()).json()["monthly"] is None
    assert not (settings.uploads_dir / "vipul").exists()
    assert list((settings.quarantine_dir / "receipts").glob("*")) == []
    assert not (settings.edits_dir / "vipul.json").exists()


def test_deleting_an_account_leaves_other_people_alone(api, reader):
    reader.answers += [receipt(), receipt()]
    send(api, content=b"mine")
    send(api, content=b"theirs", key=DEMO)

    api.delete("/me", headers=auth())

    assert len(api.get("/receipts", headers=auth(DEMO)).json()["receipts"]) == 1


def test_deleting_an_account_needs_a_key(api):
    assert api.delete("/me").status_code == 401


def test_deleting_an_account_keeps_the_daily_count(api, reader):
    reader.answers += [receipt(date=f"2026-12-0{day}") for day in (1, 2, 3)]
    for number in range(3):
        send(api, content=f"photo-{number}".encode())
    api.delete("/me", headers=auth())
    assert send(api, content=b"photo-new").status_code == 429


def api_with_owner(tmp_path, notices):
    settings = Settings(
        data_dir=tmp_path,
        access_keys={VIPUL: "vipul"},
        allowed_emails={"me@gmail.com": "vipul"},
        session_secret="s" * 40,
        email_connection="fake",
        email_sender="DoNotReply@example.azurecomm.net",
        access_contact="owner@example.com",
    )
    return TestClient(create_app(settings, make_client=lambda: object(), send_deleted=notices))


def test_the_owner_is_told_to_take_a_deleted_email_off_the_list(tmp_path):
    notices = Notices()
    api = api_with_owner(tmp_path, notices)
    assert api.delete("/me", headers=auth()).status_code == 200
    assert notices.sent == [("owner@example.com", "vipul", "me@gmail.com")]


def test_a_failed_email_does_not_fail_the_delete(tmp_path):
    api = api_with_owner(tmp_path, Notices(fail=True))
    assert api.delete("/me", headers=auth()).json() == {"deleted": 0}
