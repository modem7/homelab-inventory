# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Neutral record types. A field that is not declared here can never be saved."""

from dataclasses import asdict, dataclass, field


@dataclass
class Host:
    source: str
    name: str
    kind: str  # node | network-device | client | docker-host
    addresses: list[str] = field(default_factory=list)
    macs: list[str] = field(default_factory=list)
    aliases: list[str] = field(default_factory=list)
    model: str = ""
    state: str = ""


@dataclass
class Guest:
    source: str
    name: str
    kind: str  # vm | ct
    vmid: int = 0
    node: str = ""
    state: str = ""
    addresses: list[str] = field(default_factory=list)
    macs: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)


@dataclass
class Container:
    source: str
    host: str
    name: str
    image: str = ""
    state: str = ""
    health: str = ""
    ports: list[str] = field(default_factory=list)
    networks: dict[str, str] = field(default_factory=dict)
    labels: dict[str, str] = field(default_factory=dict)


@dataclass
class Network:
    source: str
    name: str
    purpose: str = ""
    subnet: str = ""
    vlan: int = 0


@dataclass
class Route:
    source: str
    kind: str  # ingress | dns | tunnel | worker | port-forward
    name: str
    targets: list[str] = field(default_factory=list)
    via: str = ""
    entry: str = ""
    middlewares: list[str] = field(default_factory=list)


@dataclass
class Job:
    source: str
    name: str
    node: str = ""
    storage: str = ""
    schedule: str = ""
    guests: list[int] = field(default_factory=list)
    excluded: list[int] = field(default_factory=list)
    all_guests: bool = False
    enabled: bool = True


@dataclass
class Storage:
    source: str
    name: str
    type: str = ""
    server: str = ""


KINDS = {c.__name__.lower(): c for c in (Host, Guest, Container, Network, Route, Job, Storage)}


def as_dict(record) -> dict:
    return asdict(record)
