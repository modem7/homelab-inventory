# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Decide what is drawn. No coordinates and no markup here."""

from collections import defaultdict
from dataclasses import dataclass, field, replace

COLUMNS = ("Internet", "Edge", "Ingress", "Homelab", "Storage and backups")
INTERNET, EDGE, INGRESS, HOMELAB, STORAGE = range(5)
PUBLISHED = "Published by Traefik"
FLOWS = {"dns": "web", "serves": "web", "forwards": "web",
         "backs-up": "backup", "stored-on": "backup"}  # fmt: skip
SECURITY = ("alerts", "decisions", "bouncer")
PINNED = ("traefik", "crowdsec")  # images drawn in the Ingress column
ABOUT = {"traefik": "reverse proxy", "crowdsec": "security engine"}
NOTES = {"serves": "serves", "forwards": "port forward", "backs-up": "backs up",
         "stored-on": "stored on", "alerts": "alerts", "decisions": "decisions",
         "bouncer": "bouncer"}  # fmt: skip
BUILT_IN = ("web", "backup", "security")  # our words, never redacted
OTHER = "Other"
# What an app is for, on the Summary tab. Also our words; overrides.yml may add its own.
GROUPS = ("Documents, notes and links", "Files and photos", "Home and everyday tools",
          "Sign-in and passwords", "Security", "Running the homelab", OTHER)  # fmt: skip


@dataclass
class Item:
    id: str  # box:<n>, never built from a name
    label: str
    column: int
    note: str = ""
    stale: str = ""
    dim: bool = False
    fixed: bool = False  # our own label, not data
    role: str = ""  # image name of a pinned container
    count: int = 0  # containers inside
    children: list = field(default_factory=list)  # guests inside a node
    apps: list = field(default_factory=list)  # (name, image, running)
    networks: list = field(default_factory=list)
    tones: list = field(default_factory=list)  # Networks tab: a colour for each of `apps`
    details: list = field(default_factory=list)  # (heading, text)
    about: str = ""  # our own description line, never data
    tone: str = ""  # colour of the accent bar; empty takes it from the lines
    focal: bool = False  # the one card the eye should find first
    listed: bool = False  # its names are drawn even where apps are not
    # Summary tab only.
    sub: str = ""  # data: the line under the title
    figure: str = ""  # a number we counted
    caption: str = ""  # our own words under the number
    chips: list = field(default_factory=list)  # (group name, how many apps)
    # Every app tab only.
    group: str = ""  # what an app is for, one of `every.GROUPS`
    via: str = ""  # "traefik" or "tunnel" for an app that has a public address

    @property
    def summary(self) -> str:
        """Kept apart from `note`, so redaction never rewrites the word "apps"."""
        if self.count:
            return f"{self.count} app{'s' if self.count > 1 else ''}"
        return self.note


@dataclass
class Edge:
    id: str
    source: str
    target: str
    flow: str
    label: str = ""  # data: what an override calls this link
    note: str = ""  # our own words, shown when there is no label
    tone: str = ""  # how it is coloured, where that is finer than the flow


@dataclass
class Model:
    items: list  # top level, in column order
    edges: list
    entries: list  # {"label", "box", "boxes", "edges"}
    headings: tuple = COLUMNS
    down: bool = False  # columns become rows, read from the top
    figures: list = field(default_factory=list)  # Summary tab: (tone, number, our words)
    collected: str = ""  # Summary tab: when the inventory was read
    totals: dict = field(default_factory=dict)  # Summary tab: plain counts, for the counts copy
    hint: str = ""  # our own words under the drawing, in place of the usual ones

    def walk(self):
        def down(items):
            for item in items:
                yield item
                yield from down(item.children)

        yield from down(self.items)


def capital(name: str) -> str:
    """A machine name as drawn. DNS names and addresses stay as written."""
    first = name[:1].upper()
    # "ß" would become "SS", which redaction could no longer match.
    return name if "." in name or ":" in name or len(first) != 1 else first + name[1:]


def shown(graph):
    """The graph with its machine names as drawn. Only the diagram uses it."""
    labels = {k: capital(v) if k in graph.machines else v for k, v in graph.labels.items()}
    return replace(graph, labels=labels)


def image_name(image: str) -> str:
    return image.split("@")[0].rsplit("/", 1)[-1].split(":")[0]


class _Builder:
    def __init__(self, inventory, graph, overview):
        self.records, self.g = inventory["records"], graph
        targets = {x["to"] for x in graph.links if x["kind"] == "backs-up"}
        self.links = [
            x for x in graph.links
            if x["kind"] not in ("is", "runs", "member", "dns")
            and not (x["kind"] == "stored-on" and x["from"] not in targets)
        ]  # fmt: skip
        # Hostnames that Cloudflare knows; anything else is reached on the LAN.
        self.cloudflare = {
            r["name"].casefold()
            for r in self.records["route"]
            if r["source"] == "cloudflare" and r["kind"] in ("dns", "tunnel")
        }
        self.sources = inventory["sources"]
        self.overview = {str(n).casefold() for n in overview}
        self.items = []  # every box, in creation order
        self.top = []
        self.by_key = {}  # link end -> box
        self.parent = {}  # guest box id -> node box
        self.runs_on = {}  # pinned app box id -> its machine box
        self.ingress = None  # the Traefik box web lines go through
        self.backed = defaultdict(set)  # box id -> backup edge ids
        self.app_keys = {}  # (box id, app name) -> container link end
        self.fronts = {}  # host box id -> its box of published apps

    def add(self, key, label, column, parent=None, **values):
        item = Item(f"box:{len(self.items)}", label, column, **values)
        self.items.append(item)
        (parent.children if parent else self.top).append(item)
        if parent:
            self.parent[item.id] = parent
        self.by_key[key] = item
        return item

    def stale(self, source) -> str:
        state = self.sources.get(source, {})
        return (state.get("read") or "never") if state.get("status") == "stale" else ""

    def boxes(self):
        g = self.g
        members = defaultdict(list)
        for ident, root in g.canonical.items():
            members[root].append(g.machines[ident])
        runs = {x["to"]: x["from"] for x in g.links if x["kind"] == "runs"}
        docker = set(g.canonical[m.id] for m in g.machines.values() if m.kind == "docker")
        used = {x[side] for x in self.links for side in ("from", "to")}
        # A public address that belongs to a machine is that machine.
        wans = {x["from"]: x["to"] for x in g.links
                if x["kind"] == "is" and x["from"].startswith("wan:")}  # fmt: skip
        used |= {wans[end] for end in used if end in wans}
        roots = [r for r in members if r not in g.hidden]
        drawn = [
            r for r in roots
            if r in docker or r in used or r in runs
            or any(m.kind in ("node", "guest") for m in members[r])
        ]  # fmt: skip
        nodes = [r for r in drawn if any(m.kind == "node" for m in members[r])]
        order = lambda r: (g.name(r).casefold(), r)  # noqa: E731
        for root in sorted(nodes, key=order) + sorted(set(drawn) - set(nodes), key=order):
            first = members[root][0]
            kinds = {m.kind for m in members[root]}
            column = HOMELAB
            about = ""
            if "node" in kinds:
                about = "Proxmox node"
            elif "guest" in kinds:
                about = "virtual guest"
            elif "device" in kinds:
                about = "network device"
                column = EDGE
            elif not kinds & {"node", "guest"} and g.name(root).casefold() in self.overview:
                column = INGRESS
            parent = self.by_key.get(runs.get(root))
            sources = (m.record.get("source", "") for m in members[root])
            stale = next((d for d in map(self.stale, sources) if d), "")
            state = first.record.get("state", "")
            item = self.add(root, g.name(root), column, parent, stale=stale, about=about,
                            dim=state in ("stopped", "offline"))  # fmt: skip
            addresses = sorted({a for m in members[root] for a in m.ips})
            if addresses:
                item.details.append(("Addresses", ", ".join(addresses)))
        for ident, root in g.canonical.items():
            if root in self.by_key:
                self.by_key[ident] = self.by_key[root]
        for wan, machine in wans.items():
            if machine in self.by_key:
                self.by_key[wan] = self.by_key[machine]

    def published(self, host):
        if host.id not in self.fronts:
            box = self.add(f"published:{host.id}", PUBLISHED, host.column, host, fixed=True,
                           stale=host.stale)  # fmt: skip
            self.runs_on[box.id] = host
            self.fronts[host.id] = box
        return self.fronts[host.id]

    def containers(self):
        g = self.g
        published = {x["to"] for x in self.links
                     if x["kind"] == "serves" and x["from"].startswith("name:")
                     and x["label"] == "traefik"}  # fmt: skip
        docker = {m.name: self.by_key.get(g.canonical[m.id])
                  for m in g.machines.values() if m.kind == "docker"}  # fmt: skip
        for c in sorted(self.records["container"], key=lambda c: (c["name"].casefold(), c["host"])):
            key = f"container:{c['host']}/{c['name']}"
            host = docker.get(c["host"])
            if key in g.hidden or host is None:
                continue
            running = c["state"] == "running"
            networks = [f"{n} {a}".strip() for n, a in sorted(c["networks"].items())]
            wanted = {c["name"].casefold(), f"{c['host']}/{c['name']}".casefold()}
            role = image_name(c["image"])
            if role in PINNED or wanted & self.overview:
                pinned = self.add(
                    key, c["name"], INGRESS, note=f"on {host.label}", role=role,
                    dim=not running, stale=self.stale(c["source"]), networks=networks,
                    details=[("Image", c["image"])], about=ABOUT.get(role, ""),
                    focal=role == "traefik",
                )  # fmt: skip
                self.runs_on[pinned.id] = host
                # The linker's Traefik host, when it could tell which one that is.
                if role == "traefik" and c["host"] == (g.traefik_host or c["host"]):
                    self.ingress = self.ingress or pinned
                continue
            host.stale = host.stale or self.stale(c["source"])
            if key in published:
                # A box of its own, so a line to it does not seem to reach the rest.
                host = self.published(host)
            self.by_key[key] = host
            self.app_keys[host.id, c["name"]] = key
            host.apps.append((c["name"], c["image"], running))
            host.networks += [n for n in networks if n not in host.networks]
        def total(item):
            return len(item.apps) + sum(total(child) for child in item.children)

        for item in self.items:
            if not item.role:
                item.count = total(item)

    def end(self, key):
        """The box for one link end, creating the outside-world boxes as needed."""
        if key in self.by_key:
            return self.by_key[key]
        kind, _, rest = key.partition(":")
        if kind == "name":
            if "dns:web" not in self.by_key:
                self.add("dns:web", "Visitors", INTERNET, fixed=True,
                         about="the public internet")
            if "dns:edge" not in self.by_key:
                self.add("dns:edge", "Cloudflare", EDGE, fixed=True, about="public DNS")
            self.by_key[key] = self.by_key["dns:edge"]
        elif kind == "wan":
            self.add(key, self.g.name(key), EDGE)
        elif kind == "external":
            self.add(key, self.g.name(key), INTERNET)
        elif kind == "storage" and key not in self.g.hidden:
            self.add(key, self.g.name(key), STORAGE)
        elif kind == "net":
            return None
        return self.by_key.get(key)

    def edges(self):
        found, names = {}, defaultdict(set)  # names: hostname -> link ends it serves
        for x in self.links:
            if x["from"].startswith("name:") and x["kind"] == "serves":
                names[x["from"]].add(x["to"])
        ingress = self.ingress

        def join(source, target, flow, label="", note=""):
            if source is None or target is None or source is target:
                return None
            key = (source.id, target.id, flow)
            if key not in found:
                found[key] = Edge(f"edge:{len(found)}", source.id, target.id, flow, label, note)
            return found[key].id

        paths = {}
        for x in self.links:
            kind, flow = x["kind"], FLOWS.get(x["kind"])
            if flow is None:
                flow = "security" if x["kind"] in SECURITY else x["kind"]
            # A hostname gets its boxes below, and only if Cloudflare knows it.
            served = kind == "serves" and x["from"].startswith("name:")
            source = None if served else self.end(x["from"])
            target = self.end(x["to"])
            note = NOTES.get(kind, "")
            if kind == "stored-on":
                join(source, target, flow, note=note)
                continue
            if kind == "backs-up" and source is not None:
                # One line per node and target; 40 guest lines would swamp the picture.
                line = join(self.parent.get(source.id, source), target, flow, note=note)
                if line:
                    self.backed[source.id].add((line, target.id))
                continue
            if kind == "serves":
                hops = []
                name = x["from"].removeprefix("name:").casefold()
                if not x["from"].startswith("name:"):
                    hops.append(source)
                elif {name, f"*.{name.partition('.')[2]}"} & self.cloudflare:
                    edge_box = self.end(x["from"])
                    hops += [self.by_key["dns:web"], edge_box]
                if x["label"] == "traefik" and ingress is not None:
                    hops.append(ingress)
                hops.append(target)
                ids = [join(a, b, flow, note=self._hop(a, b))
                       for a, b in zip(hops, hops[1:], strict=False)]  # fmt: skip
                paths.setdefault(x["from"], []).append((hops, [i for i in ids if i], x["to"]))
                continue
            label = x["label"] if x["origin"] == "override" else ""
            join(source, target, flow, label, note)
        return list(found.values()), paths

    def _hop(self, source, target) -> str:
        """Our own words for one step of a web request."""
        if source is None or target is None:
            return ""
        if source is self.by_key.get("dns:web"):
            return "public dns"
        if source is self.by_key.get("dns:edge"):
            return "https" if target is self.ingress else "tunnel"
        return "route" if source is self.ingress else "serves"

    def onward(self, box, edges):
        """The boxes and edges from a machine through to where it is backed up."""
        boxes, lines, todo = [], [], [box]
        while todo:
            here = todo.pop()
            host = self.runs_on.get(here)
            if host is not None:
                boxes.append(host.id)
                todo.append(host.id)
            found = sorted(self.backed.get(here, ()))
            found += [(e.id, e.target) for e in edges if e.source == here and e.flow == "backup"
                      and not self._grouped(here, e)]  # fmt: skip
            for line, target in found:
                if line not in lines:
                    lines.append(line)
                    boxes.append(target)
                    todo.append(target)
        return boxes, lines

    def _grouped(self, box, edge) -> bool:
        """A node's line that stands for its guests, not for the node itself."""
        return any(edge.id == line for found in self.backed.values() for line, _ in found)

    def route_path(self, routes, edges):
        boxes, lines = [], []
        for hops, ids, _ in routes:
            boxes += [h.id for h in hops if h is not None]
            lines += ids
            if hops[-1] is not None:
                more = self.onward(hops[-1].id, edges)
                boxes, lines = boxes + more[0], lines + more[1]
        return boxes, lines

    def entries(self, edges, paths):
        """What can be picked: machines and apps first, then hostnames."""
        own, named = [], []

        def entry(label, box, boxes, lines):
            return {"label": label, "box": box,
                    "boxes": sorted(set(boxes)), "edges": sorted(set(lines))}  # fmt: skip

        for item in self.items:
            boxes, lines = self.onward(item.id, edges)
            # A node stands for its guests too: their backup lines are drawn from it.
            below = [c for child in item.children for c in (child, *child.children)]
            inside = [self.onward(child.id, edges) for child in below]
            boxes += [c.id for c in below] + [b for more in inside for b in more[0]]
            lines += [x for more in inside for x in more[1]]
            host = self.runs_on.get(item.id) if item.label == PUBLISHED else None
            if host is None:
                own.append(entry(item.label, item.id, [item.id, *boxes], lines))
            for name, _, _ in item.apps:
                key = self.app_keys[item.id, name]
                to_app = [r for routes in paths.values() for r in routes if r[2] == key]
                more = self.route_path(to_app, edges)
                own.append(entry(f"{name} ({(host or item).label})", item.id,
                                 [item.id, *boxes, *more[0]], [*lines, *more[1]]))  # fmt: skip
        for key, routes in sorted(paths.items()):
            last = routes[0][0][-1]
            if key not in self.g.hidden and last is not None:
                named.append(entry(self.g.name(key), last.id, *self.route_path(routes, edges)))
        return own + named

    def panels(self, edges, entries):
        label = {i.id: i.label for i in self.items}
        for host, box in self.fronts.items():
            label[box.id] = f"published on {label[host]}"
        for item in self.items:
            seen = []
            for e in edges:
                if item.id in (e.source, e.target):
                    seen.append((f"{e.flow} link", f"{label[e.source]} -> {label[e.target]}"))
            item.details += seen
            for _, target in sorted(self.backed.get(item.id, ())):
                item.details.append(("Backed up to", label[target]))
            item.details += [("Network", n) for n in item.networks]


def build(inventory, graph, overview=()) -> Model:
    b = _Builder(inventory, graph, overview)
    b.boxes()
    b.containers()
    edges, paths = b.edges()
    entries = b.entries(edges, paths)
    b.panels(edges, entries)
    b.top.sort(key=lambda i: i.column)
    return Model(b.top, edges, entries)
