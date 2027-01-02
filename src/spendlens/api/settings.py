"""The API's settings, all read from environment variables.

SPENDLENS_DATA_DIR      where uploads and landed receipts are kept (default data/app)
SPENDLENS_ACCESS_KEYS   who may use the API, as user:key pairs, like "vipul:k1,demo:k2"
SPENDLENS_DAILY_UPLOADS how many new receipts one user may send per day (default 20)
SPENDLENS_DAILY_UPLOADS_TOTAL  how many new receipts all users together may send per day
                        (default 60), a ceiling on the AI bill
SPENDLENS_MODEL         the AI model that reads receipts
SPENDLENS_DOCS          "true" shows the API's own pages at /docs; off unless set

Signing in (all optional; with none set, only access keys work):
SPENDLENS_ALLOWED_EMAILS   who may sign in, like "me@gmail.com=vipul,friend@example.com".
                        "=vipul" ties an email to an existing user's receipts; without it
                        the email gets a user id of its own
SPENDLENS_SESSION_SECRET   signs sign-in sessions; a long random value, at least 32 characters
SPENDLENS_GOOGLE_CLIENT_ID turns on "Sign in with Google" (a Google Cloud OAuth client id)
SPENDLENS_APPLE_BUNDLE_ID  turns on "Sign in with Apple" for the iPhone app (its bundle ID)
SPENDLENS_EMAIL_CONNECTION turns on email codes: an Azure Communication Services connection
                        string, or "console" to print codes in the server's terminal locally
SPENDLENS_EMAIL_SENDER     the address codes come from, like DoNotReply@....azurecomm.net
SPENDLENS_ACCESS_CONTACT   the owner's email, where requests to join go; never shown on the page

Each upload is a paid AI call, so the API never runs open to everyone: every request
needs one of the access keys. Keys live in Key Vault or a local .env file, never in Git.
"""

import hashlib
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from spendlens.extract.receipt import MODEL

MIN_KEY_LENGTH = 16
MIN_SECRET_LENGTH = 32
# A user id names folders on disk, so it is kept to plain letters, digits, - and _.
USER_ID = re.compile(r"^[a-z0-9_-]{1,40}$")


@dataclass(frozen=True)
class Settings:
    data_dir: Path = Path("data/app")
    # key -> user_id, so a request's key tells us whose receipts it is about.
    access_keys: dict[str, str] = field(default_factory=dict)
    daily_uploads_total: int = 60
    daily_uploads: int = 20
    model: str = MODEL
    # The /docs pages list every route and keep a pasted key in the browser, so a public
    # server leaves them off. Turn them on for local testing.
    docs: bool = False
    # email -> user_id of everyone who may sign in.
    allowed_emails: dict[str, str] = field(default_factory=dict)
    session_secret: str = ""
    google_client_id: str = ""
    apple_bundle_id: str = ""
    email_connection: str = ""
    email_sender: str = ""
    access_contact: str = ""

    @property
    def sign_in(self) -> bool:
        """Signing in needs a session secret and someone on the allow-list."""
        return bool(self.session_secret and self.allowed_emails)

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def landing_dir(self) -> Path:
        return self.data_dir / "landing"

    @property
    def quarantine_dir(self) -> Path:
        return self.data_dir / "quarantine"

    @property
    def usage_dir(self) -> Path:
        return self.data_dir / "usage"

    @property
    def edits_dir(self) -> Path:
        return self.data_dir / "edits"

    @property
    def signin_dir(self) -> Path:
        return self.data_dir / "signin"

    @property
    def budgets_dir(self) -> Path:
        return self.data_dir / "budgets"

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            data_dir=Path(os.getenv("SPENDLENS_DATA_DIR", "data/app")),
            access_keys=parse_access_keys(os.getenv("SPENDLENS_ACCESS_KEYS", "")),
            daily_uploads=int(os.getenv("SPENDLENS_DAILY_UPLOADS", "20")),
            daily_uploads_total=int(os.getenv("SPENDLENS_DAILY_UPLOADS_TOTAL", "60")),
            model=os.getenv("SPENDLENS_MODEL", MODEL),
            docs=os.getenv("SPENDLENS_DOCS", "").strip().lower() == "true",
            allowed_emails=parse_allowed_emails(os.getenv("SPENDLENS_ALLOWED_EMAILS", "")),
            session_secret=check_secret(os.getenv("SPENDLENS_SESSION_SECRET", "").strip()),
            google_client_id=os.getenv("SPENDLENS_GOOGLE_CLIENT_ID", "").strip(),
            apple_bundle_id=os.getenv("SPENDLENS_APPLE_BUNDLE_ID", "").strip(),
            email_connection=os.getenv("SPENDLENS_EMAIL_CONNECTION", "").strip(),
            email_sender=os.getenv("SPENDLENS_EMAIL_SENDER", "").strip(),
            access_contact=os.getenv("SPENDLENS_ACCESS_CONTACT", "").strip(),
        )


def parse_access_keys(text: str) -> dict[str, str]:
    """ "vipul:k1,demo:k2" -> {"k1": "vipul", "k2": "demo"}. Rejects short or repeated keys."""
    keys: dict[str, str] = {}
    for pair in filter(None, (part.strip() for part in text.split(","))):
        user, sep, key = pair.partition(":")
        user, key = user.strip(), key.strip()
        if not sep or not user or not key:
            raise ValueError("SPENDLENS_ACCESS_KEYS wants user:key pairs separated by commas")
        if len(key) < MIN_KEY_LENGTH:
            raise ValueError(f"the access key for {user} is shorter than {MIN_KEY_LENGTH}")
        if key in keys:
            raise ValueError("two users have the same access key")
        keys[key] = user
    return keys


def parse_allowed_emails(text: str) -> dict[str, str]:
    """ "a@x.com=vipul,b@y.com" -> {"a@x.com": "vipul", "b@y.com": "u_<12 hex>"}."""
    allowed: dict[str, str] = {}
    for part in filter(None, (piece.strip() for piece in text.split(","))):
        email, _, user = part.partition("=")
        email, user = email.strip().lower(), user.strip()
        if "@" not in email:
            raise ValueError(f"SPENDLENS_ALLOWED_EMAILS has {email!r}, which isn't an email")
        user = user or "u_" + hashlib.sha256(email.encode()).hexdigest()[:12]
        if not USER_ID.fullmatch(user):
            raise ValueError(f"user id {user!r} may use only a-z, 0-9, - and _")
        allowed[email] = user
    return allowed


def check_secret(secret: str) -> str:
    if secret and len(secret) < MIN_SECRET_LENGTH:
        raise ValueError(f"SPENDLENS_SESSION_SECRET is shorter than {MIN_SECRET_LENGTH}")
    return secret
