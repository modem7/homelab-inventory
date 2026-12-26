# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
from ..records import Container, Host
from .base import Result, get, require

ALLOWED_LABELS = (
    "com.docker.compose.project",
    "com.docker.compose.service",
    "com.docker.compose.depends_on",
    "traefik.enable",
)


def _ports(ports) -> list[str]:
    return sorted(
        {f"{p['PublicPort']}->{p['PrivatePort']}/{p['Type']}" for p in ports if p.get("PublicPort")}
    )


def collect(settings, env, session) -> Result:
    session.headers["Authorization"] = f"Bearer {require(env, 'DOCKHAND_TOKEN')}"
    api = settings["url"].rstrip("/") + "/api"
    records, stale = [], []

    for environment in get(session, f"{api}/environments").json():
        name, env_id = environment["name"], environment["id"]
        response = session.get(f"{api}/containers", params={"env": env_id}, timeout=20)
        # Checked first: an unreachable host may also come with an error status.
        if response.headers.get("X-Dockhand-Env-Error"):
            stale.append(name)
            continue
        response.raise_for_status()
        hostname = get(session, f"{api}/host", env=env_id).json()["hostname"]
        # Dockhand has no address for the machine it runs on, so config.yml can give one.
        address = (settings.get("addresses") or {}).get(name) or environment.get("host")
        if address == "edge-agent":  # a connection type, not an address
            address = None
        records.append(
            Host(
                source="dockhand",
                name=hostname,
                kind="docker-host",
                addresses=[address] if address else [],
                aliases=[name],
            )
        )
        for c in response.json():
            labels = c.get("labels") or {}
            records.append(
                Container(
                    source="dockhand",
                    host=hostname,
                    name=c["name"],
                    image=c.get("image", ""),
                    state=c.get("state", ""),
                    health=c.get("health") or "",
                    ports=_ports(c.get("ports") or []),
                    networks={
                        n: v.get("ipAddress", "") for n, v in (c.get("networks") or {}).items()
                    },
                    labels={k: labels[k] for k in ALLOWED_LABELS if k in labels},
                )
            )
    return Result(records, stale_hosts=stale)
