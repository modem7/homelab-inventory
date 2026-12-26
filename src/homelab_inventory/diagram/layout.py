# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Ask elkjs where things go, and give back plain rectangles and lines."""

import json
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

ROWS, MOST, GAP = 10, 4, 16  # a long app list runs into columns
CHAR = 0.602  # advance width of DejaVu Sans Mono, per unit of font size
TITLE, SMALL, NAME, LINE, PAD = 13, 10, 10.5, 16, 18
BOLD = 0.66  # a generous advance for the bold system font that names are drawn in
NARROW, SHORT = 168, 56  # no card is smaller than this


class NodeError(Exception):
    pass


def node_dir() -> Path:
    set_to = os.environ.get("HOMELAB_INVENTORY_NODE")
    return Path(set_to) if set_to else Path(__file__).resolve().parents[3] / "node"


def node(request: dict) -> bytes:
    script = node_dir() / "render.js"
    try:
        done = subprocess.run(
            ["node", str(script)], input=json.dumps(request).encode(),
            capture_output=True, timeout=120, check=False,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired) as error:
        raise NodeError(f"node did not run: {type(error).__name__}") from error
    if done.returncode:
        message = done.stderr.decode(errors="replace").strip().splitlines()
        raise NodeError(message[-1] if message else f"node exited {done.returncode}")
    return done.stdout


@dataclass
class Box:
    item: object
    x: float
    y: float
    width: float
    height: float


@dataclass
class Layout:
    width: float
    height: float
    boxes: list  # parents before children
    lines: list  # (edge, [(x, y), ...])
    labels: dict = field(default_factory=dict)  # edge id -> (x, y) of its label


def columns(apps) -> list[tuple[float, list]]:
    """(width, apps) per column, filled downwards."""
    if not apps:
        return []
    count = min(MOST, -(-len(apps) // ROWS))
    deep = -(-len(apps) // count)
    parts = [apps[n : n + deep] for n in range(0, len(apps), deep)]
    return [(round(max(len(a[0]) for a in part) * NAME * CHAR, 1), part) for part in parts]


def _lines(item) -> list[str]:
    """The rows of text under a box's title, above any list of apps."""
    rows = [row for row in (item.about, item.summary) if row]
    if item.stale:
        rows.append(f"stale: {item.stale}")
    return rows


def label_size(text: str) -> tuple[float, float]:
    return round(len(text) * 8.5 * (CHAR + 0.06) + 10, 1), 12


def _size(item, every: bool) -> tuple[float, float]:
    rows = _lines(item)
    cols = columns(item.apps) if every or item.listed else []
    listed = sum(width for width, _ in cols) + GAP * max(0, len(cols) - 1)
    widest = max([len(item.label) * TITLE * BOLD, listed, *(len(r) * SMALL * CHAR for r in rows)])
    deep = LINE * len(rows)
    if cols:
        deep += GAP / 2 + LINE * max(len(part) for _, part in cols)
    width = max(NARROW, round(widest + 2 * PAD))
    return width, max(SHORT, round(TITLE + 2 * PAD + deep))


def _elk(item, every: bool) -> dict:
    width, height = _size(item, every)
    node_ = {"id": item.id,
             "layoutOptions": {"elk.partitioning.partition": str(item.column),
                               "elk.spacing.portPort": "14"}}  # fmt: skip
    if not item.children:
        return {**node_, "width": width, "height": height}
    top = round(_size(item, every)[1])
    node_["layoutOptions"].update({
        "elk.padding": f"[top={top},left={PAD},bottom={PAD},right={PAD}]",
        "elk.nodeSize.constraints": "MINIMUM_SIZE",
        "elk.nodeSize.minimum": f"({width},{height})",
    })  # fmt: skip
    node_["children"] = [_elk(child, every) for child in item.children]
    return node_


def _edge(edge) -> dict:
    out = {"id": edge.id, "sources": [edge.source], "targets": [edge.target]}
    said = edge.label or edge.note
    if said:
        width, height = label_size(said)
        out["labels"] = [{"text": said, "width": width, "height": height}]
    return out


def graph(model, every: bool) -> dict:
    return {
        "id": "root",
        "layoutOptions": {
            "elk.algorithm": "layered",
            "elk.direction": "DOWN" if model.down else "RIGHT",
            "elk.edgeRouting": "ORTHOGONAL",
            "elk.partitioning.activate": "true",
            "elk.hierarchyHandling": "INCLUDE_CHILDREN",
            "elk.layered.considerModelOrder.strategy": "NODES_AND_EDGES",
            "elk.spacing.nodeNode": "32",
            "elk.spacing.edgeEdge": "16",
            "elk.spacing.portPort": "14",
            "elk.spacing.edgeNode": "20",
            "elk.spacing.edgeLabel": "6",
            "elk.layered.spacing.nodeNodeBetweenLayers": "40" if model.down else "96",
            "elk.padding": "[top=56,left=32,bottom=24,right=32]",
        },
        "children": [_elk(item, every) for item in model.items],
        "edges": [_edge(e) for e in model.edges],
    }


def layout(model, every: bool) -> Layout:
    done = json.loads(node({"cmd": "layout", "graph": graph(model, every)}))
    items = {item.id: item for item in model.walk()}
    boxes, offsets = [], {"root": (0.0, 0.0)}

    def walk(parent, dx, dy):
        for child in parent.get("children", []):
            x, y = dx + child["x"], dy + child["y"]
            offsets[child["id"]] = (x, y)
            boxes.append(Box(items[child["id"]], round(x, 1), round(y, 1),
                             round(child["width"], 1), round(child["height"], 1)))  # fmt: skip
            walk(child, x, y)

    walk(done, 0.0, 0.0)
    edges = {e.id: e for e in model.edges}
    lines, labels = [], {}

    def collect(node_):
        for e in node_.get("edges", []):
            dx, dy = offsets[e.get("container", node_["id"])]
            points = []
            for section in e.get("sections", []):
                for p in [section["startPoint"], *section.get("bendPoints", []),
                          section["endPoint"]]:  # fmt: skip
                    points.append((round(p["x"] + dx, 1), round(p["y"] + dy, 1)))
            for label in e.get("labels", []):
                labels[e["id"]] = (round(label["x"] + dx, 1), round(label["y"] + dy, 1))
            if points:
                lines.append((edges[e["id"]], points))
        for child in node_.get("children", []):
            collect(child)

    collect(done)
    lines.sort(key=lambda pair: int(pair[0].id.split(":")[1]))
    return Layout(round(done["width"], 1), round(done["height"], 1), boxes, lines, labels)
