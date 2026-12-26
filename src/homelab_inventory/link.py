# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Connect records from different sources. An ambiguous match is reported, not guessed."""

from collections import defaultdict
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from . import machines as hosts
from .machines import is_address, is_ip
from .sanitise import UNNAMED

HOME = ("home-wan", "home-wan2")
LOCAL = ("localhost", "127.0.0.1", "::1")
NO_NETWORK = ("host", "none")
ORIGINLESS = "100::"  # the address Cloudflare uses when a Worker has no origin
NAMELESS = "Public address with no name in config.yml"


@dataclass
class Graph:
    machines: dict  # id -> Machine
    canonical: dict  # id -> id
    labels: dict = field(default_factory=dict)  # link end -> display name
    links: list = field(default_factory=list)
    unmatched: list = field(default_factory=list)  # (what, detail, link end)
    ambiguous: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    hidden: set = field(default_factory=set)
    roles: set = field(default_factory=set)  # public address names from config.yml
    traefik_host: str | None = None  # the Docker host whose Traefik serves the routes
    auth_middlewares: set = field(default_factory=set)  # names that ask for a login

    def add(self, start, end, kind, label="", origin="auto"):
        row = {"from": start, "to": end, "kind": kind, "label": label, "origin": origin}
        if row not in self.links:
            self.links.append(row)

    def of(self, ident):
        return self.canonical.get(ident, ident)

    def name(self, ident):
        return self.labels.get(ident, ident)

    def out(self, start, kind):
        return sorted({x["to"] for x in self.links if x["from"] == start and x["kind"] == kind})


def _port(mapping) -> tuple[str, str]:
    public, _, rest = mapping.partition("->")
    return public, rest.partition("/")[2]


class _Linker:
    def __init__(self, records, overrides, roles):
        self.records, self.overrides = records, overrides
        found = hosts.find(records, overrides["hosts"], roles)
        canonical, ambiguous = hosts.join(found)
        self.g = Graph({m.id: m for m in found}, canonical)
        self.g.roles = set(roles)
        self.g.auth_middlewares = set(overrides.get("auth_middlewares", []))
        self.g.ambiguous = [f"same {by}: {who}" for by, who in ambiguous]
        self.by_ip = defaultdict(set)
        self.by_name = defaultdict(set)
        for m in found:
            ident = canonical[m.id]
            for ip in m.ips:
                self.by_ip[ip].add(ident)
            for name in m.names:
                self.by_name[name].add(ident)
            if m.id == ident:
                self.g.labels[ident] = m.name
        self.docker = {m.name: canonical[m.id] for m in found if m.kind == "docker"}
        self.containers = defaultdict(list)  # docker host name -> containers
        for c in records["container"]:
            self.containers[c["host"]].append(c)
            self.g.labels[self.cid(c)] = f"{c['name']} ({c['host']})"
        self.traefik = self._traefik_host()
        self.g.traefik_host = self.traefik

    @staticmethod
    def cid(container):
        return f"container:{container['host']}/{container['name']}"

    def _traefik_host(self):
        if self.overrides["traefik_host"]:
            wanted = self.overrides["traefik_host"]
            if wanted not in self.containers:
                self.g.errors.append(f"traefik_host: no Docker host named {wanted}")
            return wanted
        found = {
            c["host"]
            for c in self.records["container"]
            if c["image"].split("@")[0].rsplit("/", 1)[-1].split(":")[0] == "traefik"
        }
        if len(found) == 1:
            return found.pop()
        if any(r["source"] == "traefik" for r in self.records["route"]):
            self.g.ambiguous.append(
                f"Traefik host: {len(found)} Docker hosts run a traefik image; set traefik_host"
            )
        return None

    def one(self, ids, what):
        if len(ids) > 1:
            names = ", ".join(sorted(self.g.name(i) for i in ids))
            self.g.ambiguous.append(f"{what}: {names}")
        return next(iter(ids)) if len(ids) == 1 else None

    def at(self, machine, port, proto="tcp"):
        """The container publishing this port on a machine, else the machine."""
        found = [
            self.cid(c)
            for name, ident in self.docker.items()
            if ident == machine
            for c in self.containers[name]
            if any(p == port and proto in (q, "any") for p, q in map(_port, c["ports"]))
        ]
        return found[0] if len(found) == 1 else machine

    def resolve(self, host, port, context, what):
        """The link end a target points at, or None."""
        same_host = self.containers.get(context, [])
        if is_address(host, self.g.roles):
            # Container addresses repeat between hosts, so only this host's count.
            inside = {self.cid(c) for c in same_host if host in c["networks"].values()}
            if inside:
                return self.one(inside, what)
            machine = self.one(self.by_ip.get(host, set()), what)
        else:
            named = {self.cid(c) for c in same_host if c["name"].casefold() == host.casefold()}
            if named:
                return self.one(named, what)
            machine = self.one(self.by_name.get(host.casefold(), set()), what)
        return self.at(machine, port) if machine else None

    def infrastructure(self):
        g = self.g
        for ident, root in g.canonical.items():
            if ident != root:
                g.add(ident, root, "is")
        for m in g.machines.values():
            # A machine that holds a public address is that side of the internet.
            for role in sorted(a for a in m.ips if not is_ip(a)):
                g.labels[f"wan:{role}"] = role
                g.add(f"wan:{role}", g.of(m.id), "is")
        for h in self.records["host"]:
            if UNNAMED in h["addresses"]:
                g.unmatched.append((NAMELESS, h["name"], None))
        for name, root in self.docker.items():
            members = [i for i, r in g.canonical.items() if r == root]
            if len(members) == 1:
                g.unmatched.append(("Docker host on no known machine", name, root))
        nodes = {m.name: g.of(m.id) for m in g.machines.values() if m.kind == "node"}
        for guest in self.records["guest"]:
            if guest["node"] in nodes:
                g.add(nodes[guest["node"]], g.of(f"guest:{guest['vmid']}"), "runs")
        for c in self.records["container"]:
            if c["host"] not in self.docker:
                g.unmatched.append(("Container with no Docker host", c["name"], self.cid(c)))
            for network in c["networks"]:
                if network not in NO_NETWORK:
                    ident = f"net:{c['host']}/{network}"
                    g.labels[ident] = f"{network} ({c['host']})"
                    g.add(self.cid(c), ident, "member")

    def backups(self):
        g = self.g
        for store in self.records["storage"]:
            ident = f"storage:{store['name']}"
            g.labels[ident] = store["name"]
            server = store["server"]
            if not server:
                continue
            found = self.by_ip if is_address(server, g.roles) else self.by_name
            machine = self.one(found.get(server.casefold(), set()), f"storage {store['name']}")
            if machine:
                g.add(ident, machine, "stored-on")
            else:
                g.unmatched.append(("Storage server", f"{store['name']}: {server}", ident))
        for job in self.records["job"]:
            if not job["enabled"]:
                continue
            covered = [
                guest
                for guest in self.records["guest"]
                if (not job["node"] or guest["node"] == job["node"])
                and (
                    guest["vmid"] not in job["excluded"]
                    if job["all_guests"]
                    else guest["vmid"] in job["guests"]
                )
            ]
            if not covered:
                g.unmatched.append(("Backup job covering no known guest", job["name"], None))
            for guest in covered:
                g.add(g.of(f"guest:{guest['vmid']}"), f"storage:{job['storage']}", "backs-up")

    def routes(self):
        g = self.g
        routes = self.records["route"]
        routed = {r["name"] for r in routes if r["kind"] in ("ingress", "tunnel", "worker")}
        for r in routes:
            if r["kind"] != "port-forward":
                g.labels[f"name:{r['name']}"] = r["name"]
        dns = defaultdict(list)
        for r in routes:
            if r["kind"] == "dns":
                dns[r["name"]] += r["targets"]
        for r in routes:
            start = f"name:{r['name']}"
            if r["kind"] in ("ingress", "tunnel"):
                for target in r["targets"]:
                    self.service(r, start, target)
            elif r["kind"] == "dns":
                self.dns(r, start, routed, dns)
            elif r["kind"] == "port-forward":
                self.forward(r)

    def service(self, route, start, target):
        url = urlsplit(target if "://" in target else f"//{target}")
        host, scheme = url.hostname or "", url.scheme
        port = str(url.port or {"https": 443, "ssh": 22}.get(scheme, 80))
        what = f"{route['name']} -> {target}"
        if route["kind"] == "tunnel" and host in LOCAL:
            # The connector runs on the machine itself; the tunnel's name says which.
            machine = self.one(self.by_name.get(route["via"].casefold(), set()), what)
            end = self.at(machine, port) if machine else None
        else:
            context = self.traefik if route["kind"] == "ingress" else None
            end = self.resolve(host, port, context, what)
        if end:
            self.g.add(
                start, end, "serves", route["via"] if route["kind"] == "tunnel" else "traefik"
            )
        else:
            label = "Tunnel target" if route["kind"] == "tunnel" else "Traefik service"
            self.g.unmatched.append((label, what, start))

    def dns(self, route, start, routed, records):
        g, name = self.g, route["name"]
        target, seen = next(iter(route["targets"]), ""), {name}
        while target in records and target not in seen:  # follow CNAMEs we hold
            seen.add(target)
            target = next(iter(records[target]), "")
        if target == UNNAMED:  # many servers share this name, so it is not one place
            g.unmatched.append((NAMELESS, name, start))
        elif target in HOME or target in g.roles:
            g.add(start, f"wan:{target}", "dns")
            # Cloudflare proxies web ports only, so a proxied name needs a web route.
            proxied = route["via"] == "proxied"
            if proxied and name not in routed and not name.startswith("*"):
                g.unmatched.append(("Name pointing home with no route", name, start))
        elif target.endswith(".cfargotunnel.com"):
            if not any(r["kind"] == "tunnel" and r["name"] == name for r in self.records["route"]):
                g.unmatched.append(("Tunnel name with no readable rule", name, start))
        elif target != ORIGINLESS and target:
            g.labels[f"external:{target}"] = target
            g.add(start, f"external:{target}", "dns")

    def forward(self, route):
        side, _, proto = route["entry"].partition("/")
        public, _, listening = side.rpartition(":")
        start = f"wan:{public}"
        self.g.labels[start] = public
        for target in route["targets"]:
            host, _, port = target.rpartition(":")
            what = f"{route['name']}: {target}"
            machine = self.one(self.by_ip.get(host, set()), what)
            if machine:
                end = self.at(machine, port, proto if proto in ("tcp", "udp") else "any")
                self.g.add(start, end, "forwards", f"{route['name']} {listening}/{proto}")
            else:
                self.g.unmatched.append(("Port forward", what, start))

    def end(self, text, where):
        """Resolve a name written in overrides.yml to one link end."""
        g, wanted = self.g, str(text).casefold()
        if text in g.canonical:
            return g.of(text)
        if text in g.labels:
            return text
        found = set(self.by_name.get(wanted, set()))
        for c in self.records["container"]:
            if wanted in (c["name"].casefold(), f"{c['host']}/{c['name']}".casefold()):
                found.add(self.cid(c))
        for prefix in ("name:", "storage:"):
            short = wanted.removeprefix(prefix)
            found |= {i for i in g.labels if i.casefold() == prefix + short}
        if len(found) == 1:
            return found.pop()
        reason = "is not in the inventory"
        if found:
            reason = f"matches several ({', '.join(sorted(found))})"
        g.errors.append(f"{where}: {text} {reason}")
        return None

    def apply_overrides(self):
        g = self.g
        for row in self.overrides["links"]:
            start, stop = self.end(row["from"], "links"), self.end(row["to"], "links")
            if start and stop:
                g.add(start, stop, row["kind"], row.get("label", ""), "override")
        for name in self.overrides["overview"]:
            self.end(name, "overview")
        g.hidden = {i for i in (self.end(n, "hide") for n in self.overrides["hide"]) if i}
        # Hiding a Docker host hides what runs on it.
        for name, ident in self.docker.items():
            if ident in g.hidden:
                g.hidden |= {self.cid(c) for c in self.containers.get(name, [])}
        explained = {
            x[side] for x in g.links if x["origin"] == "override" for side in ("from", "to")
        }
        # Expected to be unmatched, but still drawn if anything links to it.
        explained |= {self.end(n, "ignore") for n in self.overrides.get("ignore", [])} - {None}
        g.unmatched = sorted(
            {u for u in g.unmatched if u[2] not in explained | g.hidden}, key=lambda u: u[:2]
        )
        g.links = sorted(
            (x for x in g.links if not {x["from"], x["to"]} & g.hidden),
            key=lambda x: (x["kind"], x["from"], x["to"], x["label"], x["origin"]),
        )
        g.ambiguous = sorted(set(g.ambiguous))
        g.errors = sorted(set(g.errors))


def link(records: dict, overrides: dict, roles=()) -> Graph:
    linker = _Linker(records, overrides, roles)
    linker.infrastructure()
    linker.backups()
    linker.routes()
    linker.apply_overrides()
    return linker.g
