# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Container collection must not depend on one tool (Dockhand today).

A collector returns neutral Host and Container records. Everything after it (linking, pages,
diagram) must give the same result whatever the collector is called.
"""

import json
from pathlib import Path

from sample import empty_overrides, inventory

from homelab_inventory import pages
from homelab_inventory.link import link

SRC = Path(__file__).parent.parent / "src/homelab_inventory"
# Allowed outside collectors/: matching an app by its container name, not reading its API.
APP_NAME_LISTS = {"diagram/every.py", "diagram/summary.py"}


def renamed(old, new):
    inv = inventory()
    text = json.dumps(inv).replace(f'"source": "{old}"', f'"source": "{new}"')
    return json.loads(text)


def render(inv):
    graph = link(inv["records"], empty_overrides())
    return graph.links, pages.build(inv, graph)


def test_another_container_source_renders_the_same_docs():
    other = renamed("dockhand", "docker-agent")
    assert any(c["source"] == "docker-agent" for c in other["records"]["container"])
    assert render(other) == render(inventory())


def test_only_the_dockhand_collector_knows_dockhand():
    leaks = [
        str(p.relative_to(SRC))
        for p in SRC.rglob("*.py")
        if "dockhand" in p.read_text(encoding="utf-8").lower()
        and p.parent.name != "collectors"
        and str(p.relative_to(SRC)).replace("\\", "/") not in APP_NAME_LISTS
    ]
    assert leaks == []
