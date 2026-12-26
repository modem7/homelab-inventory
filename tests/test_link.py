# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
from sample import empty_overrides, inventory

from homelab_inventory import records as r
from homelab_inventory.link import link


def graph(*extra, **overrides):
    return link(inventory(*extra)["records"], empty_overrides(**overrides))


def pairs(g, kind):
    return {(x["from"], x["to"]) for x in g.links if x["kind"] == kind}


def unmatched(g):
    return {(what, detail) for what, detail, _ in g.unmatched}


def test_machines_guests_and_networks():
    g = graph()
    assert ("docker:apps", "guest:100") in pairs(g, "is")
    assert ("node:pve1", "guest:100") in pairs(g, "runs")
    assert pairs(g, "member") == {
        ("container:apps/proxy", "net:apps/front"),
        ("container:apps/web", "net:apps/front"),
    }
    assert ("Docker host on no known machine", "edge") in unmatched(g)


def test_backup_job_covers_its_node_minus_exclusions():
    g = graph()
    assert pairs(g, "backs-up") == {("guest:100", "storage:vault"), ("guest:101", "storage:vault")}
    assert ("Storage server", "vault: vault.example.test") in unmatched(g)


def test_disabled_job_and_job_with_no_guests():
    g = graph(
        r.Job("proxmox", "off", storage="x", all_guests=True, enabled=False),
        r.Job("proxmox", "pool", storage="x"),
    )
    assert not any(to == "storage:x" for _, to in pairs(g, "backs-up"))
    assert ("Backup job covering no known guest", "pool") in unmatched(g)


def test_container_address_resolves_only_on_the_traefik_host():
    g = graph()
    assert ("name:web.example.test", "container:apps/web") in pairs(g, "serves")


def test_traefik_host_is_reported_when_two_hosts_run_it():
    second = r.Container("dockhand", "edge", "t", image="library/traefik:latest")
    g = graph(second)
    assert any("Traefik host" in a for a in g.ambiguous)
    assert ("name:web.example.test", "container:apps/web") not in pairs(g, "serves")
    fixed = graph(second, traefik_host="apps")
    assert ("name:web.example.test", "container:apps/web") in pairs(fixed, "serves")


def test_router_with_no_target_is_not_unmatched():
    assert not any("dash." in detail for _, detail in unmatched(graph()))


def test_dns_chains_tunnels_and_port_forwards():
    g = graph()
    assert ("name:web.example.test", "wan:home-wan") in pairs(g, "dns")
    assert ("wan:home-wan", "container:apps/proxy") in pairs(g, "forwards")
    # A localhost target is found through the tunnel's name.
    assert ("name:status.example.test", "docker:edge") in pairs(g, "serves")
    found = unmatched(g)
    assert ("Name pointing home with no route", "lost.example.test") in found
    assert ("Tunnel name with no readable rule", "gone.example.test") in found
    listed = {detail for _, detail in found}
    assert not {"web.example.test", "*.example.test", "job.example.test"} & listed


def test_override_link_adds_and_explains():
    g = graph(
        hosts=[{"name": "nas", "role": "storage"}],
        links=[{"from": "storage:vault", "to": "nas", "kind": "stored-on"}],
    )
    assert ("storage:vault", "extra:nas") in pairs(g, "stored-on")
    assert not any(what == "Storage server" for what, _ in unmatched(g))
    assert g.errors == []


def test_override_names_that_are_missing_or_shared_are_errors():
    g = graph(links=[{"from": "web", "to": "nothing", "kind": "x"}], hide=["twin"])
    assert len(g.errors) == 3
    assert any("nothing is not in the inventory" in e for e in g.errors)
    assert any("web matches several" in e for e in g.errors)


def test_hidden_records_lose_their_links():
    g = graph(hide=["apps/web"])
    assert not any("container:apps/web" in (x["from"], x["to"]) for x in g.links)


def test_links_are_stable():
    first = inventory()["records"]
    second = {kind: list(reversed(rows)) for kind, rows in first.items()}
    assert link(first, empty_overrides()).links == link(second, empty_overrides()).links


def test_hiding_a_docker_host_hides_its_containers():
    g = graph(hide=["apps"])
    assert not any(
        end.startswith("container:apps/") for x in g.links for end in (x["from"], x["to"])
    )


def test_an_address_on_another_docker_host_is_not_borrowed():
    far = r.Container("dockhand", "edge", "far", networks={"front": "172.20.0.9"})
    route = r.Route("traefik", "ingress", "far.example.test", ["http://172.20.0.9:80"])
    g = graph(far, route)
    assert ("name:far.example.test", "container:edge/far") not in pairs(g, "serves")
    assert ("Traefik service", "far.example.test -> http://172.20.0.9:80") in unmatched(g)


def test_direct_names_home_are_not_unmatched():
    assert ("Name pointing home with no route", "ssh.example.test") not in unmatched(graph())


def test_unnamed_public_addresses_are_listed_not_merged():
    g = graph(
        r.Route("cloudflare", "dns", "a.example.test", ["public-unnamed"]),
        r.Host("dockhand", "vps", "docker-host", addresses=["public-unnamed"]),
    )
    what = "Public address with no name in config.yml"
    assert {(what, "a.example.test"), (what, "vps")} <= unmatched(g)
    assert not any("public-unnamed" in x["to"] for x in g.links)


def test_role_names_join_like_addresses():
    records = inventory(
        r.Host("dockhand", "vps", "docker-host", addresses=["cloud-public"]),
        r.Host("unifi", "gw", "network-device", addresses=["home-wan"]),
        r.Route("cloudflare", "dns", "c.example.test", ["cloud-public"]),
    )["records"]
    written = empty_overrides(hosts=[{"name": "cloud", "addresses": ["cloud-public"]}])
    g = link(records, written, ["cloud-public"])
    assert g.of("extra:cloud") == "docker:vps"
    assert ("wan:home-wan", "device:gw") in pairs(g, "is")
    assert ("name:c.example.test", "wan:cloud-public") in pairs(g, "dns")


def test_prefixed_override_names_are_matched_without_case():
    g = graph(hide=["Storage:VAULT", "Name:WEB.example.test"])
    assert g.errors == []
    assert {"storage:vault", "name:web.example.test"} <= g.hidden
