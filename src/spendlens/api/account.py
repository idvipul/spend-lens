"""Deleting an account: everything SpendLens keeps about one person goes, at their request.

That is their landed receipts, the photos and PDFs they sent, any receipt that didn't add
up, the kinds they changed and their budget. The daily count of paid reads stays, because
it holds only a name and keeps the daily limits from being got around, the same way a
deleted receipt keeps its count. An email on the allow-list stays there until the owner
takes it off, so the owner gets an email asking them to.
"""

import shutil
from pathlib import Path

from spendlens.contracts import EventEnvelope
from spendlens.extract.land import SOURCE, landed_path


def delete_user_data(
    *,
    user: str,
    uploads_dir: Path,
    landing_dir: Path,
    quarantine_dir: Path,
    edits_dir: Path,
    budgets_dir: Path,
) -> int:
    """Remove all of one user's data. Returns how many saved receipts were deleted."""
    deleted = 0
    for path in sorted((landing_dir / SOURCE).glob("events-*.jsonl")):
        if EventEnvelope.model_validate_json(path.read_text()).user_id == user:
            path.unlink()
            deleted += 1
    # A file a user sent is named by its receipt id, which also names its quarantine entry.
    sent = uploads_dir / user
    if sent.is_dir():
        for photo in sent.iterdir():
            (quarantine_dir / SOURCE / f"events-{photo.stem}.jsonl").unlink(missing_ok=True)
            landed_path(landing_dir, photo.stem).unlink(missing_ok=True)
        shutil.rmtree(sent)
    (edits_dir / f"{user}.json").unlink(missing_ok=True)
    (budgets_dir / f"{user}.json").unlink(missing_ok=True)
    return deleted


def send_deleted_notice(connection: str, sender: str, owner: str, user: str, email: str) -> None:
    """Tell the owner an account was deleted, with Azure Communication Services or locally."""
    who = email or user
    subject = f"{who} deleted their SpendLens account"
    text = (
        f"{who} deleted their SpendLens account, and all their receipts, photos and their "
        "budget were deleted with it.\n\n"
        "If their email is in allowed_emails in infra/web/terraform.tfvars, take it off and "
        "run make web-apply, so the email can't sign in again."
    )
    if connection == "console":
        print(f"[spendlens] {who} deleted their account; tell {owner}", flush=True)
        return
    from azure.communication.email import EmailClient

    client = EmailClient.from_connection_string(connection)
    client.begin_send(
        {
            "senderAddress": sender,
            "recipients": {"to": [{"address": owner}]},
            "content": {"subject": subject, "plainText": text},
        }
    ).result()
