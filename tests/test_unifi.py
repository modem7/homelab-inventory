# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
import pytest
import udmp

from homelab_inventory.collectors import unifi
from homelab_inventory.collectors.base import CollectorError


@pytest.fixture
def fake_udmp(monkeypatch):
    networks = [
        {
            "_id": "n1",
            "name": "LAN",
            "purpose": "corporate",
            "ip_subnet": "192.168.1.1/24",
            "vlan": 10,
            "x_passphrase": "CANARY",
        }
    ]
    stubs = {
        "require_api_config": lambda: None,
        "require_ui_config": lambda: None,
        "make_session": lambda: None,
        "make_legacy_session": lambda: None,
        "resolve_site_id": lambda s, a: "site",
        "resolve_legacy_site_name": lambda s, a: "default",
        "get_devices": lambda s, i: [
            {
                "name": "gw",
                "model": "Example Gateway 1",
                "state": "ONLINE",
                "macAddress": "AA:00",
                "ipAddress": "192.168.1.1",
            }
        ],
        "get_legacy_networks": lambda s, n: networks,
        "get_legacy_devices": lambda s, n: [{"wan1": {"ip": "1.2.3.4"}, "x_authkey": "CANARY"}],
        "get_known_clients": lambda s, n: [
            {"name": "nas", "mac": "BB:00", "use_fixedip": True, "fixed_ip": "192.168.1.3"}
        ],
        "get_port_forwards": lambda s, n: [
            {
                "name": "https",
                "enabled": True,
                "dst_port": "443",
                "proto": "tcp",
                "fwd": "192.168.1.5",
                "fwd_port": "444",
            },
            {"name": "off", "enabled": False, "dst_port": "1", "fwd": "192.168.1.6"},
        ],
    }
    for name, stub in stubs.items():
        monkeypatch.setattr(udmp, name, stub)


def test_collects_devices_clients_networks_and_forwards(fake_udmp):
    result = unifi.collect({}, {}, None)
    names = {(type(r).__name__, r.name) for r in result.records}
    assert names == {("Host", "gw"), ("Host", "nas"), ("Network", "LAN"), ("Route", "https")}
    route = next(r for r in result.records if r.name == "https")
    assert (route.entry, route.targets) == ("home-wan:443/tcp", ["192.168.1.5:444"])
    assert result.public_names == {"1.2.3.4": "home-wan"}
    assert "CANARY" not in repr(result)


def test_missing_credentials_fail_this_source_only(monkeypatch):
    def missing():
        raise udmp.ConfigError("UDMP_HOST must be set")

    monkeypatch.setattr(udmp, "require_api_config", missing)
    with pytest.raises(CollectorError):
        unifi.collect({}, {}, None)
