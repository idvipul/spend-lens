from pathlib import Path

from spendlens.contracts.schemas import render_schemas

SCHEMA_DIR = Path(__file__).resolve().parents[1] / "schemas"


def test_committed_schemas_match_the_code():
    for file_name, text in render_schemas().items():
        committed = (SCHEMA_DIR / file_name).read_text()
        assert committed == text, f"{file_name} is out of date: run `spendlens schemas`"
