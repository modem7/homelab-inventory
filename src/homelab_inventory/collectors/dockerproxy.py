# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Containers read from read-only Docker socket proxies, one per host.

Only `GET /info` and `GET /containers/json` are used. Never `inspect`: it returns environment
variables, which can hold secrets.
"""

import re

import requests

from ..records import Container, Host
from .base import CollectorError, Result, get
from .dockhand import ALLOWED_LABELS

_HEALTH = re.compile(r"\((healthy|unhealthy|health: starting)\)")


def _ports(ports) -> list[str]:
    return sorted(
        {f"{p['PublicPort']}->{p['PrivatePort']}/{p['Type']}" for p in ports if p.get("PublicPort")}
    )


def _health(status: str) -> str:
    found = _HEALTH.search(status or "")
    return found.group(1).removeprefix("health: ") if found else ""


def collect(settings, env, session):
    hosts = settings.get("hosts") or []
    if not hosts:
        raise CollectorError("dockerproxy: no hosts in config.yml")
    records, stale = [], []
    for entry in hosts:
        label, url = entry["name"], entry["url"].rstrip("/")
        try:
            hostname = get(session, f"{url}/info").json()["Name"]
            found = get(session, f"{url}/containers/json", all=1).json()
        except requests.RequestException:
            stale.append(label)
            continue
        records.append(
            Host(
                source="dockerproxy",
                name=hostname,
                kind="docker-host",
                addresses=[entry["address"]] if entry.get("address") else [],
                aliases=[label],
            )
        )
        for c in found:
            labels = c.get("Labels") or {}
            networks = (c.get("NetworkSettings") or {}).get("Networks") or {}
            records.append(
                Container(
                    source="dockerproxy",
                    host=hostname,
                    name=(c.get("Names") or ["/?"])[0].lstrip("/"),
                    image=c.get("Image", ""),
                    state=c.get("State", ""),
                    health=_health(c.get("Status", "")),
                    ports=_ports(c.get("Ports") or []),
                    networks={n: v.get("IPAddress", "") for n, v in networks.items()},
                    labels={k: labels[k] for k in ALLOWED_LABELS if k in labels},
                )
            )
    return Result(records, stale_hosts=stale)
