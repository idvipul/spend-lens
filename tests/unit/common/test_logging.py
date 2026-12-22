import json
import logging

from spendlens.common.logging import JsonFormatter, configure_logging


def test_json_lines_carry_extra_fields():
    record = logging.LogRecord("spendlens.ingest", logging.INFO, __file__, 1, "landed", None, None)
    record.events = 120
    line = json.loads(JsonFormatter().format(record))
    assert line["level"] == "INFO"
    assert line["message"] == "landed"
    assert line["events"] == 120


def test_level_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("SPENDLENS_LOG_LEVEL", "warning")
    configure_logging()
    assert logging.getLogger().level == logging.WARNING
