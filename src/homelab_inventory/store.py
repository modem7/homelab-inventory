# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
import json
from pathlib import Path

from .records import KINDS


def empty() -> dict:
    return {"sources": {}, "records": {kind: [] for kind in KINDS}, "links": []}


def load(path: Path) -> dict:
    if not path.exists():
        return empty()
    data = json.loads(path.read_text(encoding="utf-8"))
    out = empty()
    out["sources"] = data.get("sources", {})
    out["records"].update(data.get("records", {}))
    out["links"] = data.get("links", [])
    return out


def save(path: Path, inventory: dict) -> None:
    ordered = {
        "links": inventory["links"],
        "sources": inventory["sources"],
        "records": {
            kind: sorted(rows, key=lambda r: json.dumps(r, sort_keys=True))
            for kind, rows in inventory["records"].items()
        },
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(ordered, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)
