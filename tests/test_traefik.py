# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
from fakes import FakeResponse, FakeSession

from homelab_inventory.collectors import traefik


def paged(pages):
    def respond(params):
        page = params["page"]
        following = page + 1 if page < len(pages) else 1
        return FakeResponse(pages[page - 1], headers={"X-Next-Page": str(following)})

    return respond


def test_routes_join_router_service_and_middleware_types_only():
    session = FakeSession(
        {
            "/api/http/routers": paged(
                [
                    [
                        {
                            "name": "web@docker",
                            "rule": "Host(`a.example`) || Host(`b.example`)",
                            "service": "web",
                            "provider": "docker",
                            "entryPoints": ["web-tls"],
                            "middlewares": ["auth@file"],
                        }
                    ],
                    [
                        {
                            "name": "api@internal",
                            "rule": "PathPrefix(`/api`)",
                            "service": "api@internal",
                            "provider": "internal",
                        }
                    ],
                ]
            ),
            "/api/http/services": paged(
                [
                    [
                        {
                            "name": "web@docker",
                            "loadBalancer": {
                                "servers": [{"url": "http://u:CANARY@172.20.0.5:80?key=CANARY"}]
                            },
                        }
                    ]
                ]
            ),
            "/api/http/middlewares": paged(
                [[{"name": "auth@file", "type": "basicauth", "basicAuth": {"users": ["CANARY"]}}]]
            ),
        }
    )
    result = traefik.collect({"url": "http://t:8082"}, {}, session)
    assert [r.name for r in result.records] == ["a.example", "b.example"]
    route = result.records[0]
    assert route.targets == ["http://172.20.0.5:80"]
    assert route.middlewares == ["auth@file:basicauth"]
    assert "CANARY" not in repr(result)


def test_double_quoted_rules_give_routes():
    session = FakeSession(
        {
            "/api/http/routers": [{"name": "q@file", "rule": 'Host("q.example")', "service": "q"}],
            "/api/http/services": [],
            "/api/http/middlewares": [],
        }
    )
    result = traefik.collect({"url": "http://t:8082"}, {}, session)
    assert [r.name for r in result.records] == ["q.example"]
