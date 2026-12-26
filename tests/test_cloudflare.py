# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
import pytest
import requests
from fakes import FakeResponse, FakeSession

from homelab_inventory.collectors import cloudflare


def page(result):
    return {"result": result, "result_info": {"total_pages": 1}}


def test_dns_tunnel_and_worker_routes():
    session = FakeSession(
        {
            "/zones": page([{"id": "z1", "name": "example.com"}]),
            "/zones/z1/dns_records": page(
                [
                    {"type": "A", "name": "example.com", "content": "1.2.3.4", "proxied": True},
                    {"type": "TXT", "name": "example.com", "content": "CANARY"},
                ]
            ),
            "/zones/z1/workers/routes": page([{"pattern": "*.example.com/*", "script": "bouncer"}]),
            "/accounts/acc/cfd_tunnel": page(
                [
                    {"id": "t2", "name": "local", "config_src": "local"},
                    {"id": "t1", "name": "tunnel-a"},
                ]
            ),
            "/cfd_tunnel/t1/configurations": {
                "result": {
                    "config": {
                        "ingress": [
                            {
                                "hostname": "up.example.com",
                                "service": "http://u:CANARY@localhost:9090?t=CANARY",
                            },
                            {"service": "http_status:404"},
                        ]
                    }
                }
            },
        }
    )
    result = cloudflare.collect({"account_id": "acc"}, {"CLOUDFLARE_TOKEN": "t"}, session)
    got = {(r.kind, r.name, tuple(r.targets), r.via) for r in result.records}
    assert got == {
        ("dns", "example.com", ("1.2.3.4",), "proxied"),
        ("worker", "*.example.com/*", ("bouncer",), ""),
        ("tunnel", "up.example.com", ("http://localhost:9090",), "tunnel-a"),
    }
    assert "CANARY" not in repr(result)


def test_tunnel_configuration_error_fails_the_source():
    session = FakeSession(
        {
            "/zones": page([]),
            "/accounts/acc/cfd_tunnel": page([{"id": "t1", "name": "tunnel-a"}]),
            "/cfd_tunnel/t1/configurations": FakeResponse(status=503),
        }
    )
    with pytest.raises(requests.HTTPError):
        cloudflare.collect({"account_id": "acc"}, {"CLOUDFLARE_TOKEN": "t"}, session)
