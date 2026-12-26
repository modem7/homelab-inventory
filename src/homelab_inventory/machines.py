# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Join the records that describe one machine: by MAC, then IP, then name."""

import ipaddress
from collections import defaultdict
from dataclasses import dataclass, field

from .sanitise import UNNAMED

# Order decides which record names a joined machine.
RANK = ("node", "guest", "docker", "client", "device", "extra")
HOST_KINDS = {
    "node": "node",
    "docker-host": "docker",
    "client": "client",
    "network-device": "device",
}


@dataclass
class Machine:
    id: str
    kind: str
    name: str
    record: dict
    names: set = field(default_factory=set)
    ips: set = field(default_factory=set)
    macs: set = field(default_factory=set)


def is_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text)
    except ValueError:
        return False
    return True


def is_address(text: str, roles=()) -> bool:
    """An IP, or a role name that stands for one public address."""
    return is_ip(text) or text.startswith("home-wan") or (text in roles and text != UNNAMED)


def _machine(ident, kind, record, roles) -> Machine:
    return Machine(
        id=ident,
        kind=kind,
        name=record["name"],
        record=record,
        names={n.casefold() for n in [record["name"], *record.get("aliases", [])]},
        ips={a for a in record.get("addresses", []) if is_address(a, roles)},
        macs=set(record.get("macs", [])),
    )


def find(records: dict, extra: list, roles=()) -> list[Machine]:
    machines = []
    for host in records["host"]:
        kind = HOST_KINDS[host["kind"]]
        unique = kind in ("client", "device") and host["macs"]
        key = host["macs"][0] if unique else host["name"]
        machines.append(_machine(f"{kind}:{key}", kind, host, roles))
    machines += [_machine(f"guest:{g['vmid']}", "guest", g, roles) for g in records["guest"]]
    machines += [_machine(f"extra:{h['name']}", "extra", h, roles) for h in extra]
    return sorted(machines, key=lambda m: (RANK.index(m.kind), m.id))


def _clash(a: set, b: set) -> bool:
    return bool(a and b and not a & b)


def join(machines: list[Machine]) -> tuple[dict, list[tuple[str, str]]]:
    """Return {id: id of the machine's first record} and the ambiguous matches."""
    parent = {m.id: m.id for m in machines}
    groups = {m.id: [m] for m in machines}
    ambiguous = []

    def root(ident):
        while parent[ident] != ident:
            ident = parent[ident]
        return ident

    def may_join(left, right, by):
        kinds = [m.kind for m in left + right]
        if len(kinds) != len(set(kinds)) or {"node", "guest"} <= set(kinds):
            return False
        for a in left:
            for b in right:
                if by != "mac" and _clash(a.macs, b.macs):
                    return False
                if by == "name" and _clash(a.ips, b.ips):
                    return False
        return True

    for by, values in (("mac", "macs"), ("ip", "ips"), ("name", "names")):
        index = defaultdict(list)
        for m in machines:
            for value in getattr(m, values):
                index[value].append(m)
        for _, found in sorted(index.items()):
            roots = sorted({root(m.id) for m in found}, key=list(parent).index)
            if len(roots) < 2:
                continue
            members = [m for r in roots for m in groups[r]]
            if len({m.kind for m in members}) < 2:
                continue  # two records of one kind are two machines
            # All or nothing: if any two cannot be one machine, none are joined.
            merged = groups[roots[0]][:]
            for other in roots[1:]:
                if not may_join(merged, groups[other], by):
                    merged = None
                    break
                merged += groups[other]
            if merged is None:
                ambiguous.append((by, ", ".join(sorted(f"{m.kind} {m.name}" for m in members))))
                continue
            for other in roots[1:]:
                parent[other] = roots[0]
                del groups[other]
            groups[roots[0]] = merged
    return {m.id: root(m.id) for m in machines}, sorted(set(ambiguous))
