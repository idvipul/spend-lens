"""Asking to join: someone not on the list leaves their name and email, and the owner gets
an email about it.

Nothing about the person is kept but a keyed hash of their email, so each email can ask
once a day, and at most 10 requests a day go out in all: nobody can flood the owner's
inbox. An email already on the list sends nothing, and the answer is the same either way,
so the form can't be used to find out who is on the list.
"""

import hashlib
import hmac
import json
import re
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

REQUESTS_PER_DAY = 10
NAME_LENGTH = 60
ODD = re.compile(r"[^\w .,'-]")


def clean_name(name: str) -> str:
    """A name fit for an email subject: letters, spaces and a little punctuation."""
    return " ".join(ODD.sub("", name).split())[:NAME_LENGTH]


class JoinRequests:
    """Counts today's requests in one small file under signin/."""

    def __init__(self, folder: Path, secret: str):
        self.folder, self.secret = folder, secret

    def allow(self, email: str, now: float | None = None) -> bool:
        """May this email's request go out now? Counts it if so."""
        today = datetime.fromtimestamp(now or time.time(), UTC).date().isoformat()
        path = self.folder / f"join-{today}.json"
        record = json.loads(path.read_text()) if path.exists() else {"asked": []}
        key = hmac.new(self.secret.encode(), email.encode(), hashlib.sha256).hexdigest()
        if key in record["asked"] or len(record["asked"]) >= REQUESTS_PER_DAY:
            return False
        record["asked"].append(key)
        self.folder.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", dir=self.folder, delete=False) as handle:
            json.dump(record, handle)
        Path(handle.name).replace(path)
        return True


def send_join_request(connection: str, sender: str, owner: str, email: str, name: str) -> None:
    """Tell the owner who asked, with Azure Communication Services, or print it locally."""
    who = name or email
    subject = f"{who} asks to join SpendLens"
    text = (
        f"{who} ({email}) asked to join SpendLens.\n\n"
        "To let them in, add their email to allowed_emails in infra/web/terraform.tfvars "
        "and run make web-apply. Then reply to this email to tell them they can sign in.\n\n"
        "If you don't know them, you can ignore this email."
    )
    if connection == "console":
        print(f"[spendlens] join request from {who} <{email}> for {owner}", flush=True)
        return
    from azure.communication.email import EmailClient

    client = EmailClient.from_connection_string(connection)
    client.begin_send(
        {
            "senderAddress": sender,
            "recipients": {"to": [{"address": owner}]},
            "replyTo": [{"address": email}],
            "content": {"subject": subject, "plainText": text},
        }
    ).result()
