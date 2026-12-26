# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""A made-up homelab with every join the linker has to make."""

from homelab_inventory import records as r
from homelab_inventory import store

MAC_A, MAC_B = "00:00:5e:00:53:01", "00:00:5e:00:53:02"


def container(host, name, image="example/app", ip="", network="front", ports=()):
    return r.Container(
        "dockhand", host, name, image=image, state="running",
        networks={network: ip}, ports=list(ports),
    )  # fmt: skip


def inventory(*extra):
    rows = [
        r.Host("proxmox", "pve1", "node", addresses=["10.0.0.11"], aliases=["pve1"]),
        r.Host("unifi", "PVE1", "client", addresses=["10.0.0.11"], macs=[MAC_A]),
        r.Guest("proxmox", "apps", "vm", vmid=100, node="pve1", addresses=["10.0.0.20"],
                macs=[MAC_B]),
        r.Guest("proxmox", "twin", "ct", vmid=101, node="pve1"),
        r.Guest("proxmox", "twin", "ct", vmid=102, node="pve1"),
        r.Host("dockhand", "apps", "docker-host", addresses=["10.0.0.20"], aliases=["Apps"]),
        r.Host("dockhand", "edge", "docker-host", aliases=["Edge"]),
        container("apps", "proxy", image="traefik:v3", ip="172.20.0.2",
                  ports=["443->443/tcp"]),
        container("apps", "web", ip="172.20.0.3", ports=["8080->80/tcp"]),
        container("edge", "web", ip="172.20.0.3", network="host"),
        r.Route("traefik", "ingress", "web.example.test", ["http://172.20.0.3:80"],
                via="traefik", entry="https", middlewares=["auth@file:chain"]),
        r.Route("traefik", "ingress", "dash.example.test", [], via="traefik", entry="https"),
        r.Route("cloudflare", "dns", "example.test", ["home-wan"], via="proxied"),
        r.Route("cloudflare", "dns", "web.example.test", ["example.test"]),
        r.Route("cloudflare", "dns", "lost.example.test", ["example.test"], via="proxied"),
        r.Route("cloudflare", "dns", "ssh.example.test", ["example.test"]),
        r.Route("cloudflare", "dns", "*.example.test", ["example.test"]),
        r.Route("cloudflare", "dns", "status.example.test", ["abc.cfargotunnel.com"]),
        r.Route("cloudflare", "dns", "gone.example.test", ["def.cfargotunnel.com"]),
        r.Route("cloudflare", "dns", "job.example.test", ["100::"]),
        r.Route("cloudflare", "tunnel", "status.example.test", ["http://localhost:9090"],
                via="Edge"),
        r.Route("unifi", "port-forward", "HTTPS", ["10.0.0.20:443"],
                entry="home-wan:443/tcp"),
        r.Job("proxmox", "nightly", node="pve1", storage="vault", all_guests=True,
              excluded=[102]),
        r.Storage("proxmox", "vault", "pbs", server="vault.example.test"),
        *extra,
    ]  # fmt: skip
    out = store.empty()
    for row in rows:
        out["records"][type(row).__name__.lower()].append(r.as_dict(row))
    out["sources"] = {"proxmox": {"status": "ok", "read": "T1", "error": ""}}
    return out


def empty_overrides(**values):
    return {"hosts": [], "links": [], "overview": [], "hide": [], "traefik_host": "", **values}
