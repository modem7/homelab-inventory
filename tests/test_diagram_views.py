# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
import pytest
from sample import container, empty_overrides, inventory

from homelab_inventory import records as r
from homelab_inventory.diagram import model, views
from homelab_inventory.link import link


def route(name, ip, middlewares=()):
    return r.Route("traefik", "ingress", name, [f"http://{ip}:80"], via="traefik",
                   middlewares=list(middlewares))  # fmt: skip


def public(name):
    return r.Route("cloudflare", "dns", name, ["example.test"])


def sample():
    return inventory(
        container("apps", "open", ip="172.20.0.4"),
        container("apps", "safe", ip="172.20.0.5"),
        container("apps", "api", ip="172.20.0.6"),
        container("apps", "db", ip="172.20.0.7"),
        container("apps", "hidden-net", ip="172.21.0.2", network="back"),
        route("open.example.test", "172.20.0.4", ["limit@file:ratelimit"]),
        route("safe.example.test", "172.20.0.5", ["sso@file:chain"]),
        route("api.example.test", "172.20.0.6", ["mine@docker:ipallowlist"]),
        public("open.example.test"),
        public("safe.example.test"),
        public("api.example.test"),
    )


def graph(inv, **overrides):
    return link(inv["records"], empty_overrides(auth_middlewares=["sso@file"], **overrides))


def apps(m):
    return {i.label: [n for n, _, _ in i.apps] for i in m.walk() if i.apps}


def test_access_groups_published_apps_by_the_login_in_front_of_them():
    inv = sample()
    found = apps(views.access(inv, graph(inv)))
    assert "safe" in found[views.LOGIN]
    assert "open" in found[views.OPEN]
    assert found[views.ALLOW] == ["api"]


def test_access_leaves_out_what_has_no_route():
    inv = sample()
    said = [n for names in apps(views.access(inv, graph(inv))).values() for n in names]
    assert "db" not in said and "hidden-net" not in said


def test_access_lists_tunnels_apart_from_traefik():
    inv = sample()
    m = views.access(inv, graph(inv))
    names = {i.id: i.label for i in m.walk()}
    into = {names[e.source] for e in m.edges if names[e.target] == views.DIRECT}
    assert into == {"Visitors"}


def test_access_lists_a_hidden_app_nowhere():
    inv = sample()
    found = apps(views.access(inv, graph(inv, hide=["apps/open"])))
    assert all("open" not in names for names in found.values())


def test_traefik_is_linked_only_to_the_networks_it_is_on():
    inv = sample()
    m = views.networks(inv, graph(inv))
    names = {i.id: i.label for i in m.walk()}
    reached = {names[e.target] for e in m.edges}
    assert "front" in reached and "back" not in reached
    front = next(i for i in m.walk() if i.label == "front")
    shown = [n for n, _, _ in front.apps]
    assert f"{views.MARK}open" in shown and "db" in shown


def test_view_ids_do_not_collide():
    inv = sample()
    g = graph(inv)
    a, n = views.access(inv, g), views.networks(inv, g)
    assert not {i.id for i in a.walk()} & {i.id for i in n.walk()}


def test_an_ignored_name_is_not_reported_but_an_unknown_one_still_is():
    inv = sample()
    assert "lost.example.test" in str(graph(inv).unmatched)
    assert "lost.example.test" not in str(graph(inv, ignore=["lost.example.test"]).unmatched)
    assert graph(inv, ignore=["nothing"]).errors


def test_a_login_counts_even_behind_an_allow_list():
    route = {"middlewares": ["lan@file:ipallowlist", "sso@file:forwardauth"]}
    assert views._login(route, set()) == views.LOGIN


def test_machine_names_are_drawn_with_a_capital_first_letter():
    inv = inventory(
        r.Host("dockhand", "homeAssistant", "docker-host"),
        container("homeAssistant", "ha", network="host"),
        container("unknown", "thing"),
    )
    graph = model.shown(link(inv["records"], empty_overrides()))
    main = model.build(inv, graph)
    labels = {i.label for i in main.walk()}
    assert {"Pve1", "Apps", "HomeAssistant"} <= labels
    assert not {"pve1", "apps", "homeAssistant"} & labels
    nets = {i.label for i in views.networks(inv, graph).walk()}
    assert {"Apps", "HomeAssistant", "Unknown"} <= nets
    assert graph.name("name:web.example.test") == "web.example.test"


@pytest.mark.parametrize(
    ("name", "drawn"),
    [("atlas", "Atlas"), ("PBS", "PBS"), ("nas.local", "nas.local"),
     ("aa:bb:cc", "aa:bb:cc"), ("ßx", "ßx")],
)  # fmt: skip
def test_capital(name, drawn):
    assert model.capital(name) == drawn
