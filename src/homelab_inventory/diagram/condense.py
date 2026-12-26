# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Fewer boxes for the machine views: guests with little to say share a card."""

from copy import deepcopy

from .model import NOTES, PUBLISHED, Item, Model
from .views import MARK

REACHED, OTHER = "Web guests", "Other guests"


def condense(model: Model, every: bool) -> Model:
    """A copy of the machine view, drawn top down with far fewer boxes.

    A guest that only receives web traffic, or has no line at all, joins a card
    beside its neighbours. With `every`, one with apps of its own keeps its box.
    Picking a folded guest lands on its card.
    """
    out = deepcopy(model)
    out.down = True
    _inline_storage(out)
    sources = {e.source for e in out.edges}
    targets = {e.target for e in out.edges}
    other_flows = {end for e in out.edges if e.flow != "web" for end in (e.source, e.target)}
    moved = {}  # old box id -> the box that now stands for it
    cards = 0
    for host in list(out.walk()):
        if [c.label for c in host.children] == [PUBLISHED]:
            _absorb(host, host.children.pop(), moved)
        leaves = [c for c in host.children
                  if not (c.children or c.role or c.fixed or (every and c.apps))]  # fmt: skip
        reached = [c for c in leaves
                   if c.id in targets and c.id not in sources | other_flows]  # fmt: skip
        idle = [c for c in leaves if c.id not in sources | targets]
        for label, members in ((REACHED, reached), (OTHER, idle)):
            if len(members) < 2:
                continue
            card = Item(
                f"box:g{cards}", label, host.column, fixed=True, listed=True,
                about=f"{len(members)} guests",
                stale=next((m.stale for m in members if m.stale), ""),
            )  # fmt: skip
            cards += 1
            for member in members:
                moved[member.id] = card.id
                card.apps.append((member.label, "", not member.dim))
                card.details += [("Guest", member.label), *member.details]
            at = host.children.index(members[0])
            host.children = [c for c in host.children if c not in members]
            host.children.insert(at, card)
    _rewire(out, moved)
    return out


def _absorb(host, front, moved) -> None:
    """One card for a host and what it publishes, the published apps marked."""
    moved[front.id] = host.id
    marked = [(MARK + name, image, up) for name, image, up in front.apps]
    host.apps = sorted(host.apps + marked, key=lambda a: a[0].removeprefix(MARK).casefold())
    host.about = f"{host.about} · {MARK}{front.count} published"


def _inline_storage(model) -> None:
    """Say where a store lives on its card, not with a line all the way back up."""
    items = {i.id: i for i in model.walk()}
    stored = [e for e in model.edges if e.note == NOTES["stored-on"]]
    for edge in stored:
        source, target = items[edge.source], items[edge.target]
        if source.label != target.label:  # "on PBS" under PBS says nothing
            source.note = f"on {target.label}"
    model.edges = [e for e in model.edges if e not in stored]


def _rewire(model, moved) -> None:
    """Point lines and picks at the cards, and merge lines that became one."""
    kept, renamed, edges = {}, {}, []
    for edge in model.edges:
        edge.source = moved.get(edge.source, edge.source)
        edge.target = moved.get(edge.target, edge.target)
        if edge.source == edge.target:
            continue
        key = (edge.source, edge.target, edge.flow)
        if key not in kept:
            kept[key] = edge
            edges.append(edge)
        renamed[edge.id] = kept[key].id
    model.edges = edges
    for entry in model.entries:
        entry["box"] = moved.get(entry["box"], entry["box"])
        entry["boxes"] = sorted({moved.get(b, b) for b in entry["boxes"]})
        entry["edges"] = sorted({renamed[e] for e in entry["edges"] if e in renamed})
