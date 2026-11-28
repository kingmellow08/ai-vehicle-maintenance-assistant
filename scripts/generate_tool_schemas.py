#!/usr/bin/env python3
"""Generate infrastructure/environments/dev/tool_schemas.json from application/tools/catalog.py.

Terraform reads this file to build the Gateway target tool schemas, so the Lambda dispatch and the MCP schemas
can never drift apart (tests/unit/tools/test_tools.py fails if the committed file is stale).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from application.tools.catalog import TARGETS, TOOLS, mcp_schema

OUT = Path(__file__).resolve().parents[1] / "infrastructure/environments/dev/tool_schemas.json"


def render() -> str:
    doc = {t: [mcp_schema(x) for x in TOOLS if x.target == t] for t in TARGETS}
    return json.dumps(doc, indent=2) + "\n"


if __name__ == "__main__":
    OUT.write_text(render())
    print(
        f"wrote {OUT.relative_to(Path.cwd()) if OUT.is_relative_to(Path.cwd()) else OUT}: "
        f"{', '.join(f'{t}={sum(1 for x in TOOLS if x.target == t)}' for t in TARGETS)}"
    )
