# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
import re

from ..records import Route
from .base import Result, clean_url, get

HOSTS = re.compile(r"Host(?:SNI)?\(([^)]*)\)")


def _all(session, url) -> list:
    rows, page = [], 1
    while True:
        response = get(session, url, page=page, per_page=100)
        rows += response.json()
        following = int(response.headers.get("X-Next-Page", 1))
        if following <= page:
            return rows
        page = following


def _full(name, provider) -> str:
    return name if "@" in name else f"{name}@{provider}"


def collect(settings, env, session) -> Result:
    api = settings["url"].rstrip("/") + "/api/http"
    services = {
        s["name"]: [
            clean_url(x["url"]) for x in s.get("loadBalancer", {}).get("servers", []) if "url" in x
        ]
        for s in _all(session, f"{api}/services")
    }
    types = {m["name"]: m.get("type", "") for m in _all(session, f"{api}/middlewares")}
    records = []
    for router in _all(session, f"{api}/routers"):
        provider = router.get("provider", "")
        hosts = [
            h
            for group in HOSTS.findall(router.get("rule", ""))
            for h in re.findall(r"""[`"]([^`"]+)[`"]""", group)
        ]
        middlewares = [_full(m, provider) for m in router.get("middlewares", [])]
        for host in hosts:
            records.append(
                Route(
                    source="traefik",
                    kind="ingress",
                    name=host,
                    via="traefik",
                    entry=",".join(sorted(router.get("entryPoints", []))),
                    targets=sorted(services.get(_full(router.get("service", ""), provider), [])),
                    middlewares=[f"{m}:{types.get(m, '')}" for m in middlewares],
                )
            )
    return Result(records)
