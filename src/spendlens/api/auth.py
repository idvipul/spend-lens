"""Signing in: with Google, or with a 6-digit code sent by email. No passwords anywhere.

Only emails on the allow-list (SPENDLENS_ALLOWED_EMAILS) can sign in, because every
receipt read is a paid AI call. A signed-in person gets a session token: their user id
and an expiry time, signed with SPENDLENS_SESSION_SECRET, so the server can check it
without storing it. The page keeps it on the device and sends it like an access key.

An email code is kept only as a keyed hash, lasts 10 minutes and allows 5 tries.
"""

import hashlib
import hmac
import json
import re
import secrets
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

SESSION_DAYS = 30
CODE_MINUTES = 10
CODE_TRIES = 5
CODE_GAP_SECONDS = 60  # one new code a minute per email
CODES_PER_DAY = 5  # per email
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normal_email(email: str) -> str:
    return email.strip().lower()


def sign_session(user: str, secret: str, now: float | None = None) -> str:
    """A token "s1.<user>.<expiry>.<signature>" that lasts SESSION_DAYS."""
    expiry = int((now or time.time()) + SESSION_DAYS * 86400)
    body = f"s1.{user}.{expiry}"
    return f"{body}.{_signature(body, secret)}"


def session_user(token: str, secret: str, now: float | None = None) -> str | None:
    """The user a token was signed for, or None if it is forged or out of date."""
    parts = token.split(".")
    if len(parts) != 4 or parts[0] != "s1" or not parts[2].isdigit() or not secret:
        return None
    body = ".".join(parts[:3])
    if not hmac.compare_digest(parts[3], _signature(body, secret)):
        return None
    if int(parts[2]) < (now or time.time()):
        return None
    return parts[1]


def _signature(text: str, secret: str) -> str:
    return hmac.new(secret.encode(), text.encode(), hashlib.sha256).hexdigest()


class Codes:
    """Email sign-in codes, one small file per email under signin/."""

    def __init__(self, folder: Path, secret: str):
        self.folder, self.secret = folder, secret

    def _path(self, email: str) -> Path:
        return self.folder / f"{hashlib.sha256(email.encode()).hexdigest()[:32]}.json"

    def _hash(self, email: str, code: str) -> str:
        return _signature(f"code.{email}.{code}", self.secret)

    def _load(self, email: str) -> dict:
        path = self._path(email)
        return json.loads(path.read_text()) if path.exists() else {}

    def _save(self, email: str, record: dict) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", dir=self.folder, delete=False) as handle:
            json.dump(record, handle)
        Path(handle.name).replace(self._path(email))

    def new_code(self, email: str, now: float | None = None) -> str | None:
        """A fresh code for this email, or None while it is too soon for another one."""
        now = now or time.time()
        record = self._load(email)
        today = datetime.fromtimestamp(now, UTC).date().isoformat()
        sent_today = record.get("sent", {}).get(today, 0)
        if now - record.get("sent_at", 0) < CODE_GAP_SECONDS or sent_today >= CODES_PER_DAY:
            return None
        code = f"{secrets.randbelow(1_000_000):06d}"
        self._save(
            email,
            {
                "hash": self._hash(email, code),
                "expires": now + CODE_MINUTES * 60,
                "tries": 0,
                "sent_at": now,
                "sent": {today: sent_today + 1},
            },
        )
        return code

    def check(self, email: str, code: str, now: float | None = None) -> bool:
        """Is this the email's current code? A right code works once; 5 wrong ones end it."""
        now = now or time.time()
        record = self._load(email)
        if not record.get("hash") or record["expires"] < now or record["tries"] >= CODE_TRIES:
            return False
        if hmac.compare_digest(record["hash"], self._hash(email, code.strip())):
            record["hash"] = ""  # used up
            self._save(email, record)
            return True
        record["tries"] += 1
        self._save(email, record)
        return False


def verify_google(credential: str, client_id: str) -> str | None:
    """The verified email in a Google sign-in, or None. Google's library checks the
    signature, that it was made for this app (client id), and that it hasn't expired."""
    from google.auth.transport import requests
    from google.oauth2 import id_token

    try:
        claims = id_token.verify_oauth2_token(credential, requests.Request(), client_id)
    except ValueError:
        return None
    if not claims.get("email_verified"):
        return None
    return normal_email(claims.get("email", ""))


def send_code_email(connection: str, sender: str, email: str, code: str) -> None:
    """Send the code with Azure Communication Services, or print it when running locally."""
    subject = f"{code} is your SpendLens sign-in code"
    text = (
        f"Your SpendLens sign-in code is {code}.\n\n"
        f"It works for {CODE_MINUTES} minutes. If you didn't ask for it, you can ignore this email."
    )
    if connection == "console":
        print(f"[spendlens] sign-in code for {email}: {code}", flush=True)
        return
    from azure.communication.email import EmailClient

    client = EmailClient.from_connection_string(connection)
    client.begin_send(
        {
            "senderAddress": sender,
            "recipients": {"to": [{"address": email}]},
            "content": {"subject": subject, "plainText": text},
        }
    ).result()
