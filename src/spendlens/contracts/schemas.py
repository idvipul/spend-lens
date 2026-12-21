"""Write the contracts as JSON Schema files, so other tools can check data against them."""

import json
from pathlib import Path

from spendlens.contracts.envelope import SCHEMA_VERSION, EventEnvelope
from spendlens.contracts.order import PurchaseOrder

MODELS = {"event_envelope": EventEnvelope, "purchase_order": PurchaseOrder}


def render_schemas() -> dict[str, str]:
    """File name to file text, for every contract."""
    return {
        f"{name}.v{SCHEMA_VERSION}.json": json.dumps(
            model.model_json_schema(), indent=2, sort_keys=True
        )
        + "\n"
        for name, model in MODELS.items()
    }


def write_schemas(out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for file_name, text in render_schemas().items():
        path = out_dir / file_name
        path.write_text(text)
        written.append(path)
    return written
