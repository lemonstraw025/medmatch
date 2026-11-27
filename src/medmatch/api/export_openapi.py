"""Write the API's OpenAPI schema to openapi.json at the repo root.

    uv run python -m medmatch.api.export_openapi

The frontend's typed client is kept in sync with this.
"""

from __future__ import annotations

import json

from ..config import REPO_ROOT
from .app import app


def main() -> None:
    schema = app.openapi()
    out = REPO_ROOT / "openapi.json"
    out.write_text(json.dumps(schema, indent=2))
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
