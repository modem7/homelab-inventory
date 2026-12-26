# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
import pytest

from homelab_inventory.diagram import layout


def test_missing_node_step_is_reported(tmp_path, monkeypatch):
    monkeypatch.setenv("HOMELAB_INVENTORY_NODE", str(tmp_path))
    with pytest.raises(layout.NodeError):
        layout.node({"cmd": "layout", "graph": {"id": "root"}})


def test_node_lays_out_a_graph():
    child = {"id": "a", "width": 10, "height": 10}
    graph = {"id": "root", "layoutOptions": {"elk.algorithm": "layered"}, "children": [child]}
    assert b'"x"' in layout.node({"cmd": "layout", "graph": graph})
