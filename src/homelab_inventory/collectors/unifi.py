# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
import udmp

from ..records import Host, Network, Route
from .base import CollectorError, Result


def collect(settings, env, session) -> Result:
    try:
        return _collect()
    except udmp.ConfigError as error:
        raise CollectorError(str(error)) from None


def _collect() -> Result:
    udmp.require_api_config()
    udmp.require_ui_config()
    api = udmp.make_session()
    legacy = udmp.make_legacy_session()
    site = udmp.resolve_legacy_site_name(legacy, None)
    networks = udmp.get_legacy_networks(legacy, site)
    records = []

    for d in udmp.get_devices(api, udmp.resolve_site_id(api, None)):
        records.append(
            Host(
                source="unifi",
                name=d.get("name") or d.get("macAddress", ""),
                kind="network-device",
                model=d.get("model", ""),
                state=d.get("state", "").lower(),
                addresses=[d["ipAddress"]] if d.get("ipAddress") else [],
                macs=[d["macAddress"].lower()] if d.get("macAddress") else [],
            )
        )
    for c in udmp.summarize_known_clients(udmp.get_known_clients(legacy, site), networks):
        records.append(
            Host(
                source="unifi",
                name=c["name"] or c["mac"],
                kind="client",
                model=c["product_model"] or "",
                addresses=[c["ip"]] if c["ip"] else [],
                macs=[c["mac"].lower()] if c["mac"] else [],
            )
        )
    for n in udmp.summarize_networks(networks):
        records.append(
            Network(
                source="unifi",
                name=n["name"] or "",
                purpose=n["purpose"] or "",
                subnet=n["ip_subnet"] or "",
                vlan=int(n["vlan"] or 0),
            )
        )
    for f in udmp.summarize_port_forwards(udmp.get_port_forwards(legacy, site)):
        if not f["enabled"]:
            continue
        records.append(
            Route(
                source="unifi",
                kind="port-forward",
                name=f["name"] or f["dst_port"],
                entry=f"home-wan:{f['dst_port']}/{f['proto']}",
                targets=[f"{f['fwd']}:{f['fwd_port'] or f['dst_port']}"],
            )
        )

    public_names = {}
    for device in udmp.get_legacy_devices(legacy, site):
        for key, name in (("wan1", "home-wan"), ("wan2", "home-wan2")):
            ip = (device.get(key) or {}).get("ip")
            if ip:
                public_names[ip] = name
    return Result(records, public_names=public_names)
