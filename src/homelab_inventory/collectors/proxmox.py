# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
import re

import requests

from ..records import Guest, Host, Job, Storage
from .base import Result, get, require

VIRTUAL = re.compile(r"^(lo|docker|br-|veth|virbr|tun|tailscale)")
MAC = re.compile(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}")


def _ids(value) -> list[int]:
    return sorted(int(v) for v in str(value or "").split(",") if v.strip())


def _optional(session, url):
    """Guest addresses, or None when a VM has no running guest agent (a 500)."""
    response = session.get(url, params=None, timeout=20)
    if response.status_code == 500:
        return None
    response.raise_for_status()
    return response.json()["data"]


def _addresses(kind, data, macs) -> list[str]:
    interfaces = (data.get("result", []) if kind == "qemu" else data) or []
    found = []
    for nic in interfaces:
        if VIRTUAL.match(nic.get("name", "")):
            continue
        # Bridges made inside the guest have their own MACs, whatever their names.
        mac = (nic.get("hardware-address") or nic.get("hwaddr") or "").lower()
        if mac and macs and mac not in macs:
            continue
        for item in nic.get("ip-addresses") or []:
            if item.get("ip-address-type") in ("ipv4", "inet"):
                found.append(item["ip-address"])
        if nic.get("inet"):
            found.append(nic["inet"].split("/")[0])
    return found


def collect(settings, env, session) -> Result:
    session.headers["Authorization"] = f"PVEAPIToken={require(env, 'PROXMOX_TOKEN')}"
    session.verify = settings.get("verify_tls", True)
    api = settings["url"].rstrip("/") + "/api2/json"
    records, offline, warnings = [], [], []
    resources = get(session, f"{api}/cluster/resources").json()["data"]
    # Calls about an offline node or its guests are forwarded to it and fail.
    down = {i["node"] for i in resources if i["type"] == "node" and i.get("status") != "online"}

    for item in resources:
        if item.get("node") in down:
            if item["type"] == "node":
                offline.append(item["node"])
            continue
        if item["type"] == "node":
            nics = get(session, f"{api}/nodes/{item['node']}/network").json()["data"]
            records.append(
                Host(
                    source="proxmox",
                    name=item["node"],
                    kind="node",
                    aliases=[item["node"]],
                    addresses=sorted({n["address"] for n in nics if n.get("address")}),
                    state=item.get("status", ""),
                )
            )
        elif item["type"] in ("qemu", "lxc") and not item.get("template"):
            kind = item["type"]
            base = f"{api}/nodes/{item['node']}/{kind}/{item['vmid']}"
            config = get(session, f"{base}/config").json()["data"]
            nets = [v for k, v in config.items() if re.fullmatch(r"net\d+", k)]
            macs = sorted({m.lower() for v in nets for m in MAC.findall(v)})
            addresses = [m for v in nets for m in re.findall(r"\bip=([\d.]+)/", v)]
            if item.get("status") == "running":
                path = "agent/network-get-interfaces" if kind == "qemu" else "interfaces"
                try:
                    data = _optional(session, f"{base}/{path}")
                except requests.RequestException as error:
                    data = None
                    status = getattr(error.response, "status_code", None) or error
                    warnings.append(f"no addresses for {item.get('name', item['vmid'])}: {status}")
                if data:
                    addresses += _addresses(kind, data, macs)
            records.append(
                Guest(
                    source="proxmox",
                    name=item.get("name", str(item["vmid"])),
                    kind="vm" if kind == "qemu" else "ct",
                    vmid=item["vmid"],
                    node=item["node"],
                    state=item.get("status", ""),
                    addresses=sorted(set(addresses)),
                    macs=macs,
                    tags=sorted(t for t in item.get("tags", "").split(";") if t),
                )
            )

    for store in get(session, f"{api}/storage").json()["data"]:
        records.append(
            Storage(
                source="proxmox",
                name=store["storage"],
                type=store.get("type", ""),
                server=store.get("server", ""),
            )
        )
    for job in get(session, f"{api}/cluster/backup").json()["data"]:
        records.append(
            Job(
                source="proxmox",
                name=job["id"],
                node=job.get("node", ""),
                storage=job.get("storage", ""),
                schedule=job.get("schedule", ""),
                guests=_ids(job.get("vmid")),
                excluded=_ids(job.get("exclude")),
                all_guests=bool(job.get("all")),
                enabled=bool(job.get("enabled", 1)),
            )
        )
    return Result(records, stale_hosts=offline, warnings=warnings)
