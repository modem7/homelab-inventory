# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""What of the counts copy may be published: how much there is, never where the weak side is.

Everything here is a list of what may stay. The page embeds each box as JSON, so a field, a
detail or a card that is added later stays out until it is named here.
"""

import re

from .model import HOMELAB, Edge, Item, Model
from .tabs import ALL_SERVERS

TABS = ("summary", "overview")
SERVER = "server"  # a machine is "server A", and a guest on it "guest A1"
MADE_UP = "Server and guest names are made up, only to tell machines apart."
HEADINGS = {
    "summary": ("Homelab at a glance", "What we run, and how it fits together."),
    "overview": ("The machines, and what moves between them",
                 "Web traffic on its way in and backups on their way out."),
}  # fmt: skip
# Summary card -> the details that may stay. Only the first sentence of each is kept.
DETAILS = {
    "s-box:people": ("Who",),
    "s-box:door": ("Cloudflare", "Traefik", "Authentik", "CrowdSec"),
    "s-box:apps": (),
    "s-box:data": ("App databases",),
    "s-box:backup": (),
}
# The front doors of the Overview, by product: a container's own name may say more.
DOORS = {"o-box:visitors": "Visitors", "o-box:cloudflare": "Cloudflare",
         "o-box:traefik": "Traefik", "o-box:crowdsec": "CrowdSec"}  # fmt: skip


def publish(key: str, model: Model, proxied: bool = False) -> Model:
    """A new model with only what may be published. `model` is redacted and counted.

    `proxied`: Cloudflare stands in front of an app, so it is more than the public DNS.
    """
    if key == "summary":
        return _summary(model)
    return _overview(model, proxied)


def _first(text: str) -> str:
    """The first sentence: a later one says what the data does not show."""
    return text.partition(". ")[0]


def _places(number: int) -> str:
    return "place" if number == 1 else "places"


def _summary(model) -> Model:
    total = model.totals
    databases, places = total["databases"], total["places"]
    shown = {  # card -> (figure, caption)
        "s-box:people": ("", "visit a public address"),
        "s-box:door": ("", ""),
        "s-box:apps": (str(total["apps"]), "apps reachable from outside"),
        "s-box:data": (str(databases), f"app database{'' if databases == 1 else 's'}"),
        "s-box:backup": (str(places), f"{_places(places)} the servers are copied to"),
    }
    items = [
        Item(i.id, i.label, i.column, fixed=True, about=i.about,
             figure=shown[i.id][0], caption=shown[i.id][1],
             details=[(h, _first(t)) for h, t in i.details if h in DETAILS[i.id]])
        for i in model.items if i.id in DETAILS
    ]  # fmt: skip
    collected = _first(model.collected)
    if collected != model.collected:  # a source was down: say so, but not which
        collected += ". Some figures may be old"
    return Model(
        items, [], [], headings=(), collected=collected,
        figures=[("", str(total["containers"]), "containers"),
                 ("", str(total["apps"]), "apps reachable from outside"),
                 ("", str(places), f"backup {_places(places)}")],
        hint="Solid lines come from the inventory; the dashed line is assumed.",
    )  # fmt: skip


def _count(caption: str) -> str:
    """How much runs there. Anything said after it, such as "1 published", is dropped."""
    found = re.match(r"\d+ (?:container|virtual machine)s?\b", caption)
    return found[0] if found else ""


def _guests(caption: str) -> str:
    """A guest may be a container as much as a virtual machine."""
    return caption.replace("virtual machine", "guest")


def _overview(model, proxied) -> Model:
    # Every box gets a new id: a gap would show that something was left out.
    items, servers, inner = [], {}, 0
    for i in model.items:
        if i.id in DOORS:
            about = i.about
            if i.id == "o-box:cloudflare":
                # Never "public DNS": it would say that no proxy is in front.
                about = "DNS and proxy" if proxied else "DNS"
            items.append(Item(i.id, DOORS[i.id], i.column, fixed=True, about=about))
        elif i.id.startswith("o-box:server"):
            inside = []
            for m in i.children:
                inner += 1
                label = "Other guests" if m.fixed else m.label
                inside.append(Item(f"o-box:{inner}", label, m.column, fixed=m.fixed,
                                   caption=_guests(_count(m.caption))))  # fmt: skip
            servers[i.id] = f"o-box:server{len(servers) + 1}"
            items.append(Item(servers[i.id], i.label, i.column, about=i.about,
                              caption=_guests(i.caption),
                              children=inside))  # fmt: skip
    kept = {i.id: i.id for i in items if i.fixed} | servers
    edges = [
        Edge("", kept[e.source], kept[e.target], e.flow, note=e.note, tone=e.tone)
        for e in model.edges if e.tone == "web" and e.source in kept and e.target in kept
    ]  # fmt: skip
    hint = "Lines run from Traefik to the servers that publish apps"
    places = model.totals["places"]
    if places:  # one box, on one line from all servers: not who is copied where
        box = Item("o-box:backup1", f"Backups · {places} {_places(places)}", HOMELAB, fixed=True)
        items.append(box)
        if servers:
            edges.append(Edge("", ALL_SERVERS, box.id, "backup", note="copies", tone="backup"))
            hint += ", and from the servers together to their backups"
    for n, edge in enumerate(edges):
        edge.id = f"o:line{n}"
    return Model(items, edges, [], headings=(), hint=f"{hint}. {MADE_UP}")


def not_aliases(models, machines) -> list[str]:
    """The labels that are neither our own words nor exactly one alias."""
    aliases = set(machines.values())
    return sorted({i.label for m in models for i in m.walk()
                   if not i.fixed and i.label not in aliases})  # fmt: skip


def _letters(number: int) -> str:
    """A to Z, then AA, AB and so on."""
    out = ""
    while number:
        number, rest = divmod(number - 1, 26)
        out = chr(ord("A") + rest) + out
    return out


def number(models, aliases) -> None:
    """Write each one-word alias as "server A", or "guest A1" for a box inside server A.

    Both are counted in the order they are drawn.
    Only after the leak check: a real name such as "server" is found inside "server A".
    """
    aliases, names, servers = set(aliases), {}, 0
    for model in models:
        for item in model.items:
            if item.fixed or item.label not in aliases:
                continue
            if item.label not in names:
                servers += 1
                names[item.label] = (f"{SERVER} {_letters(servers)}", _letters(servers))
            item.label, letter = names[item.label]
            guests = 0
            for inner in item.children:
                if inner.fixed or inner.label not in aliases:
                    continue
                guests += 1
                inner.label = f"guest {letter}{guests}"
