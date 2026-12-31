"""A daily log of paid receipt reads, so the upload limits can't be got around.

Each read the API pays for adds one line, the user's name, to usage/<date>.txt (India
time). Deleting a receipt removes its files but not its line, so a delete never gives a
read back, and a receipt that didn't add up still counts when it is sent again.
"""

from datetime import datetime
from pathlib import Path

from spendlens.extract.land import INDIA


def _today(usage_dir: Path) -> Path:
    return usage_dir / f"{datetime.now(INDIA).date().isoformat()}.txt"


def reads_today(usage_dir: Path, user: str | None = None) -> int:
    """Paid reads so far today: one user's, or everyone's when user is None."""
    path = _today(usage_dir)
    if not path.exists():
        return 0
    names = path.read_text().split()
    return len(names) if user is None else names.count(user)


def record_read(usage_dir: Path, user: str) -> None:
    """Count one paid read for this user today."""
    path = _today(usage_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as log:
        log.write(f"{user}\n")
