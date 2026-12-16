"""Write the API contract to docs/api/openapi.json (run after changing endpoints or schemas)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import create_app  # noqa: E402

OUT = Path(__file__).resolve().parents[3] / "docs" / "api" / "openapi.json"


def render() -> str:
    # predictor=object(): the schema does not need the model.
    return (
        json.dumps(create_app(predictor=object()).openapi(), indent=2, sort_keys=True, ensure_ascii=False)
        + "\n"
    )


if __name__ == "__main__":
    OUT.write_text(render(), encoding="utf-8")
    print(f"wrote {OUT}")
