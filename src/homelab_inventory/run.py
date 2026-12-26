# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
import sys

from . import store
from .records import KINDS, as_dict
from .sanitise import sanitise


def _carry_host(previous, source, alias, last_read):
    """Old records for one unreachable host, with the host marked."""
    hosts = [
        dict(h)
        for h in previous["records"]["host"]
        if h["source"] == source and alias in h["aliases"]
    ]
    wanted = {h["name"] for h in hosts}
    for h in hosts:
        if not h["state"].startswith("unreachable since"):
            h["state"] = f"unreachable since {last_read}"
    containers = [
        c for c in previous["records"]["container"] if c["source"] == source and c["host"] in wanted
    ]
    guests = [
        g for g in previous["records"]["guest"] if g["source"] == source and g["node"] in wanted
    ]
    return hosts, containers, guests


def run(collectors, previous, names, now, private=()):
    inventory = store.empty()
    inventory["links"] = previous["links"]  # `render` recomputes them
    records = inventory["records"]
    public_names, problems = dict(names), []

    for source, collect in collectors.items():
        old = previous["sources"].get(source, {})
        try:
            result = collect()
        except Exception as error:  # one source must never stop the others
            problems.append(f"{source}: {type(error).__name__}: {error}")
            status = "stale" if old.get("read") else "failed"
            inventory["sources"][source] = {
                "status": status,
                "read": old.get("read"),
                "error": type(error).__name__,
            }
            for kind in KINDS:
                records[kind] += [r for r in previous["records"][kind] if r["source"] == source]
            continue

        inventory["sources"][source] = {"status": "ok", "read": now, "error": ""}
        public_names = {**result.public_names, **public_names}
        for record in result.records:
            records[type(record).__name__.lower()].append(as_dict(record))
        problems += [f"{source}: {warning}" for warning in result.warnings]
        for alias in result.stale_hosts:
            problems.append(f"{source}: host unreachable: {alias}")
            hosts, containers, guests = _carry_host(previous, source, alias, old.get("read"))
            records["host"] += hosts
            records["container"] += containers
            records["guest"] += guests

    inventory["records"], unnamed = sanitise(records, public_names, private)
    if unnamed and any(s["status"] != "ok" for s in inventory["sources"].values()):
        # A failed source may have left addresses unnamed, which breaks linking.
        problems.append(f"{unnamed} public address(es) unnamed while a source is down")
    elif unnamed:
        # Information, not a failure: it must not change the exit status.
        print(f"note: {unnamed} public address(es) have no name in config.yml", file=sys.stderr)
    return inventory, problems
