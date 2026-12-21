"""One place to set up logging for every SpendLens command.

Modules only ever do ``logger = logging.getLogger(__name__)`` and log; the command
that starts the run calls ``configure_logging()`` once. Two environment settings:

- SPENDLENS_LOG_LEVEL: DEBUG, INFO (default), WARNING or ERROR
- SPENDLENS_LOG_FORMAT: text (default, for your terminal) or json (for Azure and Databricks)

Never log personal details such as names, addresses or phone numbers.
"""

import json
import logging
import os
import sys
from datetime import UTC, datetime

# Fields every LogRecord has; anything else was passed with ``extra=`` and is kept.
_STANDARD_FIELDS = set(vars(logging.LogRecord("", 0, "", 0, "", None, None))) | {"message"}


class JsonFormatter(logging.Formatter):
    """One JSON object per line, so log tools can search and count fields."""

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        entry.update({k: v for k, v in vars(record).items() if k not in _STANDARD_FIELDS})
        if record.exc_info:
            entry["error"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


def configure_logging(level: str | None = None, fmt: str | None = None) -> None:
    """Send log lines to stderr, in text or JSON, at the chosen level."""
    level = (level or os.getenv("SPENDLENS_LOG_LEVEL", "INFO")).upper()
    fmt = (fmt or os.getenv("SPENDLENS_LOG_FORMAT", "text")).lower()

    handler = logging.StreamHandler(sys.stderr)
    if fmt == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%H:%M:%S")
        )

    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
