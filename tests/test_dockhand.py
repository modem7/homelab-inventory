# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
from fakes import FakeResponse, FakeSession

from homelab_inventory.collectors import dockhand

CONTAINER = {
    "id": "abc",
    "name": "web",
    "image": "nginx:1",
    "state": "running",
    "status": "Up 2 hours (healthy)",
    "health": "healthy",
    "ports": [
        {"IP": "0.0.0.0", "PrivatePort": 80, "PublicPort": 8080, "Type": "tcp"},
        {"IP": "::", "PrivatePort": 80, "PublicPort": 8080, "Type": "tcp"},
    ],
    "networks": {"front": {"ipAddress": "172.20.0.5"}},
    "labels": {"com.docker.compose.project": "p", "secret.label": "CANARY"},
    "command": "run --password CANARY",
}


def containers(params):
    if params["env"] == 2:
        return FakeResponse([], headers={"X-Dockhand-Env-Error": "unreachable"})
    return FakeResponse([CONTAINER])


def collect():
    session = FakeSession(
        {
            "/api/environments": [
                {"id": 1, "name": "Main", "host": None},
                {"id": 2, "name": "Away", "host": "192.168.1.9"},
            ],
            "/api/containers": containers,
            "/api/host": {"hostname": "dock1", "ipAddress": "unknown"},
        }
    )
    return dockhand.collect({"url": "http://dh:3000"}, {"DOCKHAND_TOKEN": "dh_x"}, session)


def test_maps_hosts_and_containers():
    result = collect()
    host, web = result.records
    assert (host.name, host.aliases, host.addresses) == ("dock1", ["Main"], [])
    assert web.host == "dock1"
    assert web.ports == ["8080->80/tcp"]
    assert web.networks == {"front": "172.20.0.5"}
    assert web.labels == {"com.docker.compose.project": "p"}
    assert web.health == "healthy"
    assert "CANARY" not in repr(result)


def test_unreachable_environment_is_reported_not_emptied():
    assert collect().stale_hosts == ["Away"]


def test_error_status_with_unreachable_header_marks_one_host_stale():
    unreachable = FakeResponse(status=502, headers={"X-Dockhand-Env-Error": "unreachable"})
    session = FakeSession(
        {
            "/api/environments": [{"id": 1, "name": "Away"}],
            "/api/containers": unreachable,
        }
    )
    result = dockhand.collect({"url": "http://dh:3000"}, {"DOCKHAND_TOKEN": "t"}, session)
    assert result.stale_hosts == ["Away"]


def test_config_can_supply_an_address_dockhand_does_not_know():
    session = FakeSession(
        {
            "/api/environments": [{"id": 1, "name": "Main", "host": None}],
            "/api/containers": [],
            "/api/host": {"hostname": "dock1"},
        }
    )
    settings = {"url": "http://dh:3000", "addresses": {"Main": "192.168.1.2"}}
    result = dockhand.collect(settings, {"DOCKHAND_TOKEN": "t"}, session)
    assert result.records[0].addresses == ["192.168.1.2"]


def test_configured_address_beats_a_connection_type():
    session = FakeSession(
        {
            "/api/environments": [
                {"id": 1, "name": "Set", "host": "edge-agent"},
                {"id": 2, "name": "Unset", "host": "edge-agent"},
            ],
            "/api/containers": [],
            "/api/host": {"hostname": "dock"},
        }
    )
    settings = {"url": "http://dh:3000", "addresses": {"Set": "10.0.0.7"}}
    result = dockhand.collect(settings, {"DOCKHAND_TOKEN": "t"}, session)
    assert [h.addresses for h in result.records] == [["10.0.0.7"], []]
