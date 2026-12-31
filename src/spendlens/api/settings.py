"""The API's settings, all read from environment variables.

SPENDLENS_DATA_DIR      where uploads and landed receipts are kept (default data/app)
SPENDLENS_ACCESS_KEYS   who may use the API, as user:key pairs, like "vipul:k1,demo:k2"
SPENDLENS_DAILY_UPLOADS how many new receipts one user may send per day (default 20)
SPENDLENS_DAILY_UPLOADS_TOTAL  how many new receipts all users together may send per day
                        (default 60), a ceiling on the AI bill
SPENDLENS_MODEL         the AI model that reads receipts
SPENDLENS_DOCS          "true" shows the API's own pages at /docs; off unless set

Each upload is a paid AI call, so the API never runs open to everyone: every request
needs one of the access keys. Keys live in Key Vault or a local .env file, never in Git.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

from spendlens.extract.receipt import MODEL

MIN_KEY_LENGTH = 16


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

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            data_dir=Path(os.getenv("SPENDLENS_DATA_DIR", "data/app")),
            access_keys=parse_access_keys(os.getenv("SPENDLENS_ACCESS_KEYS", "")),
            daily_uploads=int(os.getenv("SPENDLENS_DAILY_UPLOADS", "20")),
            daily_uploads_total=int(os.getenv("SPENDLENS_DAILY_UPLOADS_TOTAL", "60")),
            model=os.getenv("SPENDLENS_MODEL", MODEL),
            docs=os.getenv("SPENDLENS_DOCS", "").strip().lower() == "true",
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
