"""What of the counts copy may be published: how much there is, never where the weak side is.

Everything here is a list of what may stay. The page embeds each box as JSON, so a field, a
detail or a card that is added later stays out until it is named here.
"""

import re

from .model import Edge, Item, Model

TABS = ("summary", "overview")
SERVER = "server"  # every machine is "server N"
HEADINGS = {
    "summary": ("Homelab at a glance", "What we run, and how it fits together."),
    "overview": ("The machines, and what moves between them",
                 "Web traffic on its way in and backups on their way out."),
}  # fmt: skip
# Summary card -> the details that may stay. Only the first sentence of each is kept.
DETAILS = {
    "s-box:people": ("Who",),
    "s-box:door": ("Cloudflare", "Traefik", "Authentik", "CrowdSec"),
    "s-box:apps": ("Purpose",),
    "s-box:data": ("App databases",),
    "s-box:backup": (),
}
# The front doors of the Overview, by product: a container's own name may say more.
DOORS = {"o-box:visitors": "Visitors", "o-box:cloudflare": "Cloudflare",
         "o-box:traefik": "Traefik", "o-box:crowdsec": "CrowdSec"}  # fmt: skip
LINES = ("web", "backup")


def publish(key: str, model: Model) -> Model:
    """A new model with only what may be published. `model` is redacted and counted."""
    return {"summary": _summary, "overview": _overview}[key](model)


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
             chips=i.chips if i.id == "s-box:apps" else [],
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


def _overview(model) -> Model:
    items = []
    for i in model.items:
        if i.id in DOORS:
            items.append(Item(i.id, DOORS[i.id], i.column, fixed=True, about=i.about))
        elif i.id.startswith("o-box:server"):
            inside = [Item(m.id, m.label, m.column, fixed=m.fixed, caption=m.caption)
                      for m in i.children]  # fmt: skip
            items.append(Item(i.id, i.label, i.column, about=i.about, caption=i.caption,
                              children=inside))  # fmt: skip
        elif i.id.startswith("o-box:backup"):
            items.append(Item(i.id, i.label, i.column))
    kept = {i.id for i in items}
    edges = [
        Edge(e.id, e.source, e.target, e.flow, note=e.note, tone=e.tone)
        for e in model.edges if e.tone in LINES and {e.source, e.target} <= kept
    ]  # fmt: skip
    return Model(
        items, edges, [], headings=(),
        hint="Lines run from Traefik to the servers that publish apps, and from the servers to "
             "where they are copied.",
    )  # fmt: skip


def number(models, aliases) -> None:
    """Write each one-word alias as "server N", counted in the order they are drawn.

    Only after the leak check: a real name such as "server" is found inside "server 1".
    """
    aliases = sorted(set(aliases))
    if not aliases:
        return
    pattern = re.compile(rf"\b(?:{'|'.join(map(re.escape, aliases))})\b")
    order = {}

    def named(match):
        return f"{SERVER} {order.setdefault(match.group(0), len(order) + 1)}"

    for model in models:
        for item in model.walk():
            if not item.fixed:
                item.label = pattern.sub(named, item.label)
