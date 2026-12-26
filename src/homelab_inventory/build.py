# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""The `render` command: link the saved inventory and write the pages. No network."""

from pathlib import Path

import yaml

from . import overrides, pages, store
from .diagram import write
from .diagram.layout import NodeError
from .link import link


def render(docs: Path) -> tuple[list[str], list[str]]:
    """Return (errors, warnings)."""
    target = docs / "generated/inventory.json"
    if not target.exists():
        return [f"{target} does not exist: run collect first"], []
    inventory = store.load(target)
    config = yaml.safe_load((docs / "inventory/config.yml").read_text(encoding="utf-8")) or {}
    broken = []
    try:
        written, warnings = overrides.load(
            docs / "inventory/overrides.yml",
            config.get("public_names"),
            config.get("private_ranges") or [],
        )
    except (overrides.OverrideError, yaml.YAMLError) as error:
        # Still write the pages: old ones beside a new inventory would mislead.
        written, warnings, broken = overrides.empty(), [], [str(error)]

    graph = link(inventory["records"], written, (config.get("public_names") or {}).values())
    # A source that is down may be the reason a name is missing.
    down = any(s["status"] != "ok" for s in inventory["sources"].values())
    errors = broken + ([] if down else graph.errors)
    warnings += graph.errors if down else []

    inventory["links"] = graph.links
    store.save(target, inventory)
    out = docs / "generated"
    try:
        for name, text in write.diagram(inventory, graph, written).items():
            (out / name).write_text(text, encoding="utf-8")
    except (NodeError, OSError) as error:
        # The pages still matter; an older diagram is left as it was.
        errors.append(f"diagram not written: {error}")
    if not any(e.startswith("diagram not written") for e in errors):
        # Default redaction only: these are committed. A leak check failure leaves old copies.
        # Problems render already reported (bad overrides, unmatched names) are not repeated.
        problems = write.share(docs, out / "share", committed=True, warnings=warnings)
        (warnings if down else errors).extend(p for p in problems if p not in errors + warnings)
    drawn = (out / "diagram.svg").exists()
    pictures = [path for _, path in pages.PICTURES if (out / path).exists()]
    for name, text in pages.build(inventory, graph, drawn, pictures).items():
        (out / name).write_text(text, encoding="utf-8")
    return errors, warnings
