# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
from ..records import Route
from .base import Result, clean_url, get, require

API = "https://api.cloudflare.com/client/v4"


def _all(session, url, **params) -> list:
    rows, page = [], 1
    while True:
        body = get(session, url, page=page, per_page=50, **params).json()
        rows += body.get("result") or []
        if page >= (body.get("result_info") or {}).get("total_pages", 1):
            return rows
        page += 1


def collect(settings, env, session) -> Result:
    session.headers["Authorization"] = f"Bearer {require(env, 'CLOUDFLARE_TOKEN')}"
    records = []
    for zone in _all(session, f"{API}/zones"):
        for record in _all(session, f"{API}/zones/{zone['id']}/dns_records"):
            if record["type"] in ("A", "AAAA", "CNAME"):
                records.append(
                    Route(
                        source="cloudflare",
                        kind="dns",
                        name=record["name"],
                        targets=[record["content"]],
                        via="proxied" if record.get("proxied") else "",
                    )
                )
        for route in _all(session, f"{API}/zones/{zone['id']}/workers/routes"):
            records.append(
                Route(
                    source="cloudflare",
                    kind="worker",
                    name=route["pattern"],
                    targets=[route["script"]] if route.get("script") else [],
                )
            )

    account = f"{API}/accounts/{settings['account_id']}"
    for tunnel in _all(session, f"{account}/cfd_tunnel", is_deleted="false"):
        if tunnel.get("config_src") == "local":
            continue  # configured by a file on its host, so there is nothing to read
        body = get(session, f"{account}/cfd_tunnel/{tunnel['id']}/configurations").json()
        config = (body.get("result") or {}).get("config") or {}
        for rule in config.get("ingress", []):
            if rule.get("hostname"):
                records.append(
                    Route(
                        source="cloudflare",
                        kind="tunnel",
                        name=rule["hostname"],
                        targets=[clean_url(rule["service"])],
                        via=tunnel["name"],
                    )
                )
    return Result(records)
