# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""The two other ways of looking at it: what can be reached, and the Docker networks."""

from collections import defaultdict

from .model import EDGE, HOMELAB, INGRESS, INTERNET, Edge, Item, Model, capital, image_name

LOGIN = "Behind a login"
OPEN = "No Traefik login"
ALLOW = "IP allow list only"
LAN = "LAN only (not in Cloudflare)"
DIRECT = "Not through Traefik"
MARK = "● "  # published by Traefik
AUTH_TYPES = ("forwardauth", "basicauth", "digestauth")
# level: (tone, description, label on its line)
LEVELS = {
    LOGIN: ("login", "sign-in before the app", "login"),
    OPEN: ("open", "no login at the proxy", "no login"),
    ALLOW: ("allow", "limited by address", "allow list"),
    LAN: ("lan", "no public DNS record", "lan"),
    DIRECT: ("direct", "port forwards and tunnels", "bypass"),
}


class _View:
    def __init__(self, inventory, graph, prefix):
        self.records, self.g, self.prefix = inventory["records"], graph, prefix
        self.items, self.found, self.entries, self.count, self.wires = [], {}, [], 0, []

    def add(self, label, column, parent=None, **values):
        item = Item(f"{self.prefix}-box:{self.count}", label, column, **values)
        self.count += 1
        (parent.children if parent else self.items).append(item)
        return item

    def join(self, source, target, tone, note=""):
        key = (source.id, target.id)
        if key not in self.found:
            ident = f"{self.prefix}-edge:{len(self.found)}"
            self.found[key] = Edge(ident, source.id, target.id, "web", note=note, tone=tone)
        return self.found[key].id

    def entry(self, label, box, boxes, edges=()):
        self.entries.append({"label": label, "box": box.id,
                             "boxes": sorted({b.id for b in boxes}),
                             "edges": sorted(set(edges))})  # fmt: skip

    def containers(self):
        return {f"container:{c['host']}/{c['name']}": c for c in self.records["container"]
                if f"container:{c['host']}/{c['name']}" not in self.g.hidden}  # fmt: skip

    def proxy(self):
        """The key and record of the Traefik that serves the routes."""
        for key, c in sorted(self.containers().items()):
            if image_name(c["image"]) == "traefik" and c["host"] == self.g.traefik_host:
                return key, c
        return None, None

    def published(self) -> set:
        return {x["to"] for x in self.g.links
                if x["kind"] == "serves" and x["from"].startswith("name:")
                and x["label"] == "traefik"}  # fmt: skip


def _login(route, auth) -> str:
    pairs = [m.rpartition(":")[::2] for m in route.get("middlewares", [])]
    if any(name in auth or kind.casefold() in AUTH_TYPES for name, kind in pairs):
        return LOGIN
    if any(kind.casefold() == "ipallowlist" for _, kind in pairs):
        return ALLOW
    return OPEN


def access(inventory, graph, share=None) -> Model:
    """Only what a route leads to, grouped by what stands in front of it.

    `share` is the redaction rules of a share copy, or None for the committed diagram.
    """
    v = _View(inventory, graph, "a")
    g = v.g
    cloudflare = {
        r["name"].casefold()
        for r in v.records["route"]
        if r["source"] == "cloudflare" and r["kind"] in ("dns", "tunnel")
    }
    levels = defaultdict(set)
    for r in v.records["route"]:
        if r["source"] == "traefik":
            levels[r["name"]].add(_login(r, g.auth_middlewares))
    containers = v.containers()
    proxy_key, proxy = v.proxy()

    def app(end):
        c = containers.get(end)
        if c is None:
            return g.name(g.of(end)), "", True
        label = c["name"] if c["host"] == g.traefik_host else f"{c['name']} ({capital(c['host'])})"
        return label, c["image"], c["state"] == "running"

    groups = defaultdict(lambda: defaultdict(set))  # group -> app -> hostnames
    served = set()
    numbers = {}  # port forward rule name -> its number in a share copy

    def forward(x):
        # A rule name is free text, such as "pve1SSH", that no pattern can clean.
        if share is None:
            return x["label"]
        rule, _, listening = x["label"].rpartition(" ")
        if x["origin"] != "auto":
            rule, listening = x["label"], ""
        shown = f"Port forward {numbers.setdefault(rule, len(numbers) + 1)}"
        return shown if share.addresses or not listening else f"{shown} {listening}"

    for x in g.links:
        if x["kind"] == "serves" and x["from"].startswith("name:"):
            name = g.name(x["from"])
            served.add(name)
            known = {name.casefold(), f"*.{name.casefold().partition('.')[2]}"} & cloudflare
            if x["label"] != "traefik":
                groups[DIRECT][app(x["to"])].add(name)
                continue
            # Several routers can share a name; the least protected one decides.
            found = levels.get(name, {OPEN})
            level = next(k for k in (OPEN, LOGIN, ALLOW) if k in found)
            groups[level if known else LAN][app(x["to"])].add(name)
        elif x["kind"] == "forwards" and x["to"] != proxy_key:
            groups[DIRECT][app(x["to"])].add(forward(x))
    hidden_names = {g.name(i) for i in g.hidden}
    unlinked = {u[2] for u in g.unmatched}
    for name, found in levels.items():
        key = f"name:{name}"
        # A router with no service of its own, such as Traefik's dashboard.
        bare = all(not r["targets"] for r in v.records["route"]
                   if r["source"] == "traefik" and r["name"] == name)  # fmt: skip
        if bare and name not in served | hidden_names and key not in unlinked:
            known = {name.casefold(), f"*.{name.casefold().partition('.')[2]}"} & cloudflare
            level = next(k for k in (OPEN, LOGIN, ALLOW) if k in found)
            groups[level if known else LAN][(name, "", True)].add(name)

    visitors = v.add("Visitors", INTERNET, fixed=True, about="the public internet",
                     tone="public")  # fmt: skip
    edge = v.add("Cloudflare", EDGE, fixed=True, about="DNS and proxy", tone="public")
    front = v.add(proxy["name"] if proxy else "Traefik", INGRESS, fixed=not proxy,
                  about="reverse proxy", tone="public", focal=True)  # fmt: skip
    way = [visitors, edge, front]
    trunk = [v.join(visitors, edge, "public", "public dns"),
             v.join(edge, front, "public", "https")]  # fmt: skip
    for level in (LOGIN, OPEN, ALLOW, LAN, DIRECT):
        if not groups.get(level):
            continue
        tone, about, note = LEVELS[level]
        box = v.add(level, HOMELAB, fixed=True, about=about, tone=tone)
        if level == DIRECT:
            path, lines = [visitors], [v.join(visitors, box, tone, note)]
        elif level == LAN:
            path, lines = [front], [v.join(front, box, tone, note)]
        else:
            path, lines = way, [*trunk, v.join(front, box, tone, note)]
        v.entry(level, box, [*path, box], lines)
        for (label, image, up), names in sorted(groups[level].items()):
            box.apps.append((label, image, up))
            box.details.append(("Route", f"{label}: {', '.join(sorted(names))}"))
            # The app itself, so the page can show its addresses when it is chosen.
            head = "Reached as" if level == DIRECT else "Web address"
            kid = v.add(label, HOMELAB, box, details=[
                *((head, n) for n in sorted(names, key=lambda n: (len(n), n))),
                ("Protection", level)])  # fmt: skip
            v.entry(label, kid, [*path, box, kid], lines)
            for name in sorted(names):
                v.entry(name, kid, [*path, box, kid], lines)
        box.count = len(box.apps)
    return Model(v.items, list(v.found.values()), v.entries, headings=HEADINGS["access"])


def networks(inventory, graph, tone=lambda name, label: "") -> Model:
    """Every Docker network and its containers, and which of them Traefik is on.

    `tone(name, "name (Host)")` is the colour of an app.
    """
    v = _View(inventory, graph, "n")
    g = v.g
    containers = v.containers()
    proxy_key, proxy = v.proxy()
    published = v.published()
    hosts = defaultdict(list)
    for key, c in containers.items():
        hosts[c["host"]].append((key, c))
    front = None
    if proxy:
        front = v.add(proxy["name"], INGRESS, about="reverse proxy", tone="published", focal=True)
    if front:
        v.entry(front.label, front, [front])
    ids = {m.name: g.canonical[m.id] for m in g.machines.values() if m.kind == "docker"}
    for host in sorted(hosts, key=lambda h: (h != g.traefik_host, h.casefold())):
        if ids.get(host) in g.hidden:
            continue
        column = HOMELAB if host == g.traefik_host else 4
        name = capital(g.name(ids.get(host, host)))
        outer = v.add(name, column)
        nets = defaultdict(list)
        for key, c in sorted(hosts[host], key=lambda p: p[1]["name"].casefold()):
            for net in c["networks"] or {"none": ""}:
                nets[net].append((key, c))
        flat = set(nets) <= {"host", "none"}
        boxes = {}
        for net in sorted(nets):
            if flat:
                boxes[net] = outer
                continue
            boxes[net] = v.add(net, column, outer)
            v.entry(f"{net} ({name})", boxes[net], [boxes[net]])
        for net, rows in sorted(nets.items()):
            box = boxes[net]
            for key, c in rows:
                if flat and any(n.removeprefix(MARK) == c["name"] for n, _, _ in box.apps):
                    continue
                mark = MARK if key in published else ""
                box.apps.append((mark + c["name"], c["image"], c["state"] == "running"))
                box.tones.append(tone(c["name"], f"{c['name']} ({capital(c['host'])})"))
                reached = front and box is not front and (
                    key in published
                    or (host == g.traefik_host and net in proxy["networks"]
                        and net not in ("host", "none"))
                )  # fmt: skip
                lines = []
                if reached:
                    lines = [v.join(front, box, "shared", "shared net")]
                    if key in published:
                        edge = v.found[front.id, box.id]
                        edge.tone, edge.note = "published", "published"
                v.entry(f"{c['name']} ({name})", box, [box, *([front] if reached else [])], lines)
        for box in boxes.values():
            box.count = len(box.apps)
        outer.count = len({k for k, _ in hosts[host]})
    return Model(v.items, list(v.found.values()), v.entries, headings=HEADINGS["networks"])


HEADINGS = {
    "access": ("Internet", "Edge", "Ingress", "What can be reached", ""),
    "networks": ("", "", "Ingress", "Networks on the Traefik host", "Other Docker hosts"),
}
