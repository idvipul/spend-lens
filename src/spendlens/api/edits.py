"""The changes a user makes to their own receipts: a different kind of spend.

The landed receipt stays as it was read, the way the raw layer of a pipeline does. A kind
the user picks is kept beside it in edits/<user>.json and applied when the receipts are
read back, so the change is visible straight away and can be changed again.
"""

import json
import tempfile
from pathlib import Path


def _path(edits_dir: Path, user: str) -> Path:
    return edits_dir / f"{user}.json"


def load_kinds(edits_dir: Path, user: str) -> dict[str, str]:
    """receipt id -> the kind the user picked for it."""
    path = _path(edits_dir, user)
    if not path.exists():
        return {}
    return json.loads(path.read_text()).get("kinds", {})


def _save(edits_dir: Path, user: str, kinds: dict[str, str]) -> None:
    """Write the whole file at once, so a half-written file is never read."""
    edits_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=edits_dir, delete=False) as handle:
        json.dump({"kinds": kinds}, handle, indent=2, sort_keys=True)
    Path(handle.name).replace(_path(edits_dir, user))


def set_kind(edits_dir: Path, user: str, receipt_id: str, kind: str) -> None:
    kinds = load_kinds(edits_dir, user)
    kinds[receipt_id] = kind
    _save(edits_dir, user, kinds)


def forget(edits_dir: Path, user: str, receipt_id: str) -> None:
    """Drop any change to a receipt that is being deleted."""
    kinds = load_kinds(edits_dir, user)
    if kinds.pop(receipt_id, None) is not None:
        _save(edits_dir, user, kinds)
