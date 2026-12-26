# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""The `demo` command: an invented homelab, drawn by the normal `render`. No network, no secrets.

Nothing here is real: addresses and MACs are from the documentation ranges, names are made up.
Do not import the collectors: one of them reads a `.env` as soon as it is imported.
"""

import hashlib
import json
from pathlib import Path

from . import build, store
from . import records as r
from .sanitise import sanitise

MARKER = ".homelab-inventory-demo"
INPUTS = ("inventory/config.yml", "inventory/overrides.yml", "generated/inventory.json")
READ = "2026-01-15 03:00 UTC"
PUBLIC = {"203.0.113.10": "home-wan"}

CONFIG = """\
# Invented settings for the demo. See config.example.yml for a real one.
public_names:
  203.0.113.10: home-wan
"""

OVERRIDES = """\
# Invented facts for the demo: what no API can report.
hosts:
  - name: battery
    role: uninterruptible power supply
links:
  - {from: battery, to: cedar, kind: power, label: UPS}
  - {from: crowdsec, to: traefik, kind: decisions}
  - {from: crowdsec, to: Gateway, kind: bouncer}
auth_middlewares:
  - chain-sso@file
own_login:
  - authentik
  - nextcloud (Library)
  - vaultwarden (Library)
  - gitea (Workshop)
  - homeassistant (Hearth)
public:
  - homepage
purposes:
  gitea: Code and builds
  mosquitto: Home and tools
"""

# Machines and their last address byte in 192.0.2.0/24.
ADDRESS = {
    "gateway": 1, "rack-switch": 2, "study-switch": 3, "landing-ap": 4,
    "cedar": 11, "juniper": 12,
    "portal": 21, "library": 22, "resolver": 23, "workshop": 31, "hearth": 32, "keeper": 33,
    "scratch": 39, "lookout": 50, "strongroom": 60, "laptop": 120,
}  # fmt: skip
# Docker host -> (name, image, {published port: port inside}, network)
CONTAINERS = {
    "portal": [
        ("traefik", "traefik:v3", {80: 80, 443: 443}, "front"),
        ("crowdsec", "example/crowdsec:latest", {}, "front"),
        ("authentik", "example/authentik:latest", {}, "front"),
        ("authentik-postgres", "postgres:17", {}, "sso"),
        ("authentik-redis", "redis:8", {}, "sso"),
        ("homepage", "example/homepage:latest", {}, "front"),
    ],
    "library": [
        ("bookstack", "example/bookstack:latest", {6875: 80}, "docs"),
        ("bookstack-mariadb", "mariadb:11", {}, "docs"),
        ("paperless", "example/paperless-ngx:latest", {8000: 8000}, "paper"),
        ("paperless-redis", "redis:8", {}, "paper"),
        ("nextcloud", "nextcloud:31", {8081: 80}, "files"),
        ("nextcloud-postgres", "postgres:17", {}, "files"),
        ("vaultwarden", "example/vaultwarden:latest", {8082: 80}, "vault"),
        ("trilium", "example/notes:latest", {8083: 8080}, "docs"),
        ("syncthing", "example/syncthing:latest", {8384: 8384}, "files"),
    ],
    "workshop": [
        ("gitea", "example/gitea:1", {3000: 3000, 2222: 22}, "code"),
        ("jenkins", "example/jenkins:lts", {8084: 8080}, "code"),
        ("grafana", "example/grafana:latest", {3002: 3000}, "watch"),
        ("prometheus", "example/prometheus:latest", {9090: 9090}, "watch"),
        ("uptime-kuma", "example/uptime-kuma:2", {3001: 3001}, "watch"),
        ("ntfy", "example/ntfy:latest", {8085: 80}, "watch"),
        ("cloudflared", "example/cloudflared:latest", {}, "edge"),
        ("restic-backup", "example/restic:latest", {}, "code"),
    ],
    "hearth": [
        ("homeassistant", "example/home-assistant:stable", {8123: 8123}, "host"),
        ("esphome", "example/esphome:latest", {6052: 6052}, "home"),
        ("mosquitto", "eclipse-mosquitto:2", {1883: 1883}, "home"),
    ],
    "lookout": [
        ("pihole", "example/pihole:latest", {8086: 80}, "dns"),
        ("unbound", "example/unbound:latest", {}, "dns"),
    ],
}
STOPPED = ("restic-backup",)
# name -> (Traefik's target, middleware, is it in public DNS)
SSO, OPEN, ALLOW = "chain-sso@file:chain", "headers@file:headers", "lan-only@file:ipallowlist"
ROUTES = {
    "home": ("http://homepage:3000", OPEN, True),
    "login": ("http://authentik:9000", OPEN, True),
    "wiki": ("http://192.0.2.22:6875", SSO, True),
    "paper": ("http://192.0.2.22:8000", SSO, True),
    "cloud": ("http://192.0.2.22:8081", OPEN, True),
    "passwords": ("http://192.0.2.22:8082", OPEN, True),
    "notes": ("http://192.0.2.22:8083", OPEN, True),
    "git": ("http://192.0.2.31:3000", OPEN, True),
    "build": ("http://192.0.2.31:8084", SSO, True),
    "graphs": ("http://192.0.2.31:3002", ALLOW, True),
    "metrics": ("http://192.0.2.31:9090", OPEN, False),
    "notify": ("http://192.0.2.31:8085", SSO, True),
    "house": ("http://192.0.2.32:8123", OPEN, True),
    "devices": ("http://192.0.2.32:6052", SSO, True),
    "dns": ("http://192.0.2.50:8086", ALLOW, False),
}


def _ip(name: str) -> str:
    return f"192.0.2.{ADDRESS[name]}"


def _mac(name: str) -> str:
    return f"00:00:5e:00:53:{ADDRESS[name]:02x}"


def _hosts() -> list:
    rows = [
        r.Host("unifi", label, "network-device", addresses=[_ip(key)], macs=[_mac(key)],
               model=model, state="online")
        for key, label, model in (
            ("gateway", "Gateway", "Example Gateway"),
            ("rack-switch", "Rack switch", "Example Switch 16"),
            ("study-switch", "Study switch", "Example Switch 8"),
            ("landing-ap", "Landing AP", "Example Access Point"),
        )
    ]  # fmt: skip
    rows += [
        r.Host("proxmox", node, "node", addresses=[_ip(node)], aliases=[node], state="online")
        for node in ("cedar", "juniper")
    ]
    rows += [
        r.Host("unifi", name, "client", addresses=[_ip(name)], macs=[_mac(name)])
        for name in ("lookout", "strongroom", "laptop")
    ]
    rows += [
        r.Host("docker", name, "docker-host", addresses=[_ip(name)], aliases=[name.title()])
        for name in CONTAINERS
    ]
    return rows


def _guests() -> list:
    return [
        r.Guest("proxmox", name, kind, vmid=vmid, node=node, state=state,
                addresses=[_ip(name), *extra], macs=[_mac(name)], tags=tags)
        for name, kind, vmid, node, state, extra, tags in (
            ("portal", "vm", 101, "cedar", "running", [], ["docker"]),
            ("library", "vm", 102, "cedar", "running", [], ["docker"]),
            ("resolver", "ct", 103, "cedar", "running", [], ["dns"]),
            ("scratch", "vm", 199, "cedar", "stopped", [], []),
            ("workshop", "vm", 201, "juniper", "running", [], ["docker"]),
            ("hearth", "ct", 202, "juniper", "running", ["2001:db8:1::32"], ["docker"]),
            ("keeper", "vm", 203, "juniper", "running", [], ["backup"]),
        )
    ]  # fmt: skip


def _containers() -> list:
    out, last = [], 130
    for host, rows in CONTAINERS.items():
        for name, image, ports, network in rows:
            last += 1
            address = "" if network == "host" else f"198.51.100.{last}"
            out.append(
                r.Container(
                    "docker", host, name, image=image,
                    state="exited" if name in STOPPED else "running",
                    ports=[f"{public}->{inside}/tcp" for public, inside in ports.items()],
                    networks={network: address},
                )
            )  # fmt: skip
    return out


def _routes() -> list:
    def dns(name, target, proxied=True):
        return r.Route("cloudflare", "dns", name, [target], via="proxied" if proxied else "")

    rows = [dns("example.com", "home-wan")]
    for label, (target, middleware, public) in ROUTES.items():
        name = f"{label}.example.com" if public else f"{label}.example.test"
        rows.append(r.Route("traefik", "ingress", name, [target], via="traefik", entry="https",
                            middlewares=[middleware]))  # fmt: skip
        if public:
            rows.append(dns(name, "example.com"))
    rows += [
        r.Route("traefik", "ingress", "proxy.example.test", [], via="traefik", entry="https",
                middlewares=[SSO]),
        # No DNS record for the tunnel: a real one points outside the documentation domains.
        r.Route("cloudflare", "tunnel", "status.example.com", ["http://localhost:3001"],
                via="Workshop"),
        dns("blog.example.com", "example.net", proxied=False),
        r.Route("cloudflare", "worker", "example.com/.well-known/*", ["well-known"]),
        r.Route("unifi", "port-forward", "HTTPS", [f"{_ip('portal')}:443"],
                entry="home-wan:443/tcp"),
        r.Route("unifi", "port-forward", "Git over SSH", [f"{_ip('workshop')}:2222"],
                entry="home-wan:2222/tcp"),
    ]  # fmt: skip
    return rows


def _rest() -> list:
    return [
        r.Network("unifi", "Main", "corporate", "192.0.2.1/24", 1),
        r.Network("unifi", "Devices", "corporate", "198.51.100.1/26", 20),
        r.Network("unifi", "Visitors Wi-Fi", "guest", "198.51.100.65/26", 30),
        r.Storage("proxmox", "keeper", "pbs", server=_ip("keeper")),
        r.Storage("proxmox", "strongroom", "nfs", server=_ip("strongroom")),
        r.Storage("proxmox", "fast-disks", "lvmthin"),
        r.Storage("proxmox", "glacier", "cifs", server="glacier.example.net"),
        r.Job("proxmox", "nightly", storage="keeper", schedule="01:00", all_guests=True,
              excluded=[199, 203]),
        r.Job("proxmox", "weekly", storage="strongroom", schedule="sun 03:30",
              guests=[101, 102, 202, 203]),
        r.Job("proxmox", "monthly", storage="glacier", schedule="sat 04:00", guests=[102]),
    ]  # fmt: skip


def records() -> dict:
    """The invented records, before `sanitise`."""
    out = store.empty()["records"]
    for record in [*_hosts(), *_guests(), *_containers(), *_routes(), *_rest()]:
        out[type(record).__name__.lower()].append(r.as_dict(record))
    return out


def inventory() -> dict:
    """What `collect` would have saved."""
    out = store.empty()
    out["records"], _ = sanitise(records(), PUBLIC)
    out["sources"] = {
        name: {"status": "ok", "read": READ, "error": ""}
        for name in ("cloudflare", "docker", "proxmox", "traefik", "unifi")
    }
    return out


def _hashes(folder: Path) -> dict:
    return {
        name: hashlib.sha256((folder / name).read_bytes()).hexdigest()
        if (folder / name).is_file() else None
        for name in INPUTS
    }  # fmt: skip


def refusal(out: Path) -> str | None:
    """Why `out` must not be written to. Only a new, empty or unchanged demo folder may be."""
    if not out.exists():
        return None
    if not out.is_dir():
        return f"{out} is not a folder"
    if not any(out.iterdir()):
        return None
    try:
        made = json.loads((out / MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        made = None
    if made == _hashes(out):
        return None
    return f"{out} is not empty and is not an unchanged demo: choose another folder"


def create(out: Path) -> tuple[list[str], list[str]]:
    """Write the invented homelab to `out` and render it. Returns (errors, warnings)."""
    (out / "inventory").mkdir(parents=True, exist_ok=True)
    (out / "inventory/config.yml").write_text(CONFIG, encoding="utf-8")
    (out / "inventory/overrides.yml").write_text(OVERRIDES, encoding="utf-8")
    store.save(out / "generated/inventory.json", inventory())
    errors, warnings = build.render(out)
    (out / MARKER).write_text(json.dumps(_hashes(out)), encoding="utf-8")
    return errors, warnings
