# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
import pytest
import requests
from fakes import FakeSession

from homelab_inventory.cli import chosen_sources
from homelab_inventory.collectors import dockerproxy

CONTAINER = {
    "Names": ["/web"],
    "Image": "nginx:1",
    "State": "running",
    "Status": "Up 2 hours (healthy)",
    "Ports": [
        {"IP": "0.0.0.0", "PrivatePort": 80, "PublicPort": 8080, "Type": "tcp"},
        {"IP": "::", "PrivatePort": 80, "PublicPort": 8080, "Type": "tcp"},
    ],
    "NetworkSettings": {"Networks": {"front": {"IPAddress": "172.20.0.5"}}},
    "Labels": {"com.docker.compose.project": "p", "secret.label": "CANARY"},
    "Command": "run --password CANARY",
}


def collect(extra=None):
    routes = {"/info": {"Name": "dock1"}, "/containers/json": [CONTAINER], **(extra or {})}
    settings = {"hosts": [{"name": "Main", "url": "http://a:2375/"}]}
    return dockerproxy.collect(settings, {}, FakeSession(routes))


def test_maps_hosts_and_containers():
    result = collect()
    host, web = result.records
    assert (host.source, host.name, host.aliases) == ("dockerproxy", "dock1", ["Main"])
    assert (web.name, web.ports, web.health) == ("web", ["8080->80/tcp"], "healthy")
    assert web.networks == {"front": "172.20.0.5"}
    assert web.labels == {"com.docker.compose.project": "p"}
    assert "CANARY" not in repr(result)


def test_only_listing_endpoints_are_read():
    session = FakeSession({"/info": {"Name": "d"}, "/containers/json": []})
    dockerproxy.collect({"hosts": [{"name": "m", "url": "http://a"}]}, {}, session)
    assert [u.rsplit("/", 1)[1] for u, _ in session.calls] == ["info", "json"]


def test_unreachable_host_is_stale_not_emptied():
    class Down(FakeSession):
        def get(self, url, params=None, timeout=None):
            raise requests.ConnectionError("down")

    result = dockerproxy.collect({"hosts": [{"name": "m", "url": "http://a"}]}, {}, Down({}))
    assert (result.records, result.stale_hosts) == ([], ["m"])


def test_no_hosts_is_an_error():
    with pytest.raises(Exception, match="no hosts"):
        dockerproxy.collect({}, {}, FakeSession({}))


def test_one_container_source_is_read():
    both = {"dockhand": {}, "dockerproxy": {}, "unifi": {}, "container_source": "dockerproxy"}
    assert chosen_sources(both) == ["unifi", "dockerproxy"]
    assert chosen_sources({"dockhand": {}, "unifi": {}}) == ["unifi", "dockhand"]


def test_two_container_sources_without_a_choice_is_refused():
    with pytest.raises(SystemExit):
        chosen_sources({"dockhand": {}, "dockerproxy": {}})
    with pytest.raises(SystemExit):
        chosen_sources({"dockhand": {}, "container_source": "dockerproxy"})
