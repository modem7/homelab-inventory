# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
import pytest
from fakes import FakeResponse, FakeSession

from homelab_inventory.collectors import proxmox

ROUTES = {
    "/cluster/resources": {
        "data": [
            {"type": "node", "node": "n1", "status": "online", "cpu": 0.5},
            {
                "type": "qemu",
                "vmid": 100,
                "name": "vm1",
                "node": "n1",
                "status": "running",
                "uptime": 99,
                "tags": "b;a",
            },
            {"type": "lxc", "vmid": 101, "name": "ct1", "node": "n1", "status": "stopped"},
            {"type": "qemu", "vmid": 9000, "name": "tmpl", "node": "n1", "template": 1},
        ]
    },
    "/nodes/n1/network": {"data": [{"iface": "vmbr0", "address": "192.168.1.2"}]},
    "/qemu/100/config": {"data": {"net0": "virtio=AA:BB:CC:00:00:01,bridge=vmbr1"}},
    "/qemu/100/agent/network-get-interfaces": {
        "data": {
            "result": [
                {
                    "name": "eth0",
                    "ip-addresses": [{"ip-address": "192.168.1.10", "ip-address-type": "ipv4"}],
                },
                {
                    "name": "docker0",
                    "ip-addresses": [{"ip-address": "172.17.0.1", "ip-address-type": "ipv4"}],
                },
            ]
        }
    },
    "/lxc/101/config": {"data": {"net0": "name=eth0,hwaddr=AA:BB:CC:00:00:02,ip=192.168.1.11/24"}},
    "/lxc/101/interfaces": FakeResponse(status=500),
    "/storage": {"data": [{"storage": "nas", "type": "cifs", "server": "192.168.1.3"}]},
    "/cluster/backup": {
        "data": [{"id": "job1", "schedule": "08:00", "storage": "nas", "all": 1, "exclude": "101"}]
    },
}
ENV = {"PROXMOX_TOKEN": "u@pam!t=CANARY"}


def collect():
    session = FakeSession(ROUTES)
    return proxmox.collect({"url": "https://pve:8006"}, ENV, session), session


def test_guests_have_addresses_and_macs():
    result, session = collect()
    guests = {r.name: r for r in result.records if type(r).__name__ == "Guest"}
    assert set(guests) == {"vm1", "ct1"}
    assert guests["vm1"].addresses == ["192.168.1.10"]
    assert guests["vm1"].macs == ["aa:bb:cc:00:00:01"]
    assert guests["vm1"].tags == ["a", "b"]
    assert guests["ct1"].addresses == ["192.168.1.11"]
    assert session.headers["Authorization"] == "PVEAPIToken=u@pam!t=CANARY"


def test_nodes_storage_and_jobs():
    result, _ = collect()
    by_type = {type(r).__name__: r for r in result.records}
    assert by_type["Host"].addresses == ["192.168.1.2"]
    assert by_type["Storage"].server == "192.168.1.3"
    assert by_type["Job"].all_guests and by_type["Job"].excluded == [101]


@pytest.mark.parametrize("status", ["offline", "unknown"])
def test_offline_node_is_stale_and_its_guests_are_not_queried(status):
    routes = dict(ROUTES)
    routes["/cluster/resources"] = {
        "data": [
            {"type": "node", "node": "n2", "status": status},
            {"type": "qemu", "vmid": 200, "name": "away", "node": "n2", "status": "unknown"},
        ]
    }
    result = proxmox.collect({"url": "https://pve:8006"}, ENV, FakeSession(routes))
    assert result.stale_hosts == ["n2"]
    assert not [r for r in result.records if type(r).__name__ in ("Host", "Guest")]


def test_refused_guest_addresses_are_reported_not_hidden():
    routes = dict(ROUTES)
    routes["/qemu/100/agent/network-get-interfaces"] = FakeResponse(status=403)
    result = proxmox.collect({"url": "https://pve:8006"}, ENV, FakeSession(routes))
    assert result.warnings == ["no addresses for vm1: 403"]


def test_interfaces_that_are_not_the_guests_network_cards_are_ignored():
    routes = dict(ROUTES)
    routes["/qemu/100/agent/network-get-interfaces"] = {
        "data": {
            "result": [
                {
                    "name": "eth0",
                    "hardware-address": "aa:bb:cc:00:00:01",
                    "ip-addresses": [{"ip-address": "192.168.1.10", "ip-address-type": "ipv4"}],
                },
                {
                    "name": "BR_A_x",
                    "hardware-address": "02:42:00:00:00:09",
                    "ip-addresses": [{"ip-address": "172.20.0.1", "ip-address-type": "ipv4"}],
                },
            ]
        }
    }
    result = proxmox.collect({"url": "https://pve:8006"}, ENV, FakeSession(routes))
    vm = next(r for r in result.records if r.name == "vm1")
    assert vm.addresses == ["192.168.1.10"]
