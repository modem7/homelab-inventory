# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
from sample import container, empty_overrides, inventory

from homelab_inventory import records as r
from homelab_inventory.diagram import model
from homelab_inventory.link import link


def build(inv=None, **overrides):
    inv = inv or inventory()
    graph = link(inv["records"], empty_overrides(**overrides))
    return model.build(inv, graph, overrides.get("overview", []))


def box(m, label):
    return next(i for i in m.walk() if i.label == label)


def lines(m, flow):
    name = {i.id: i.label for i in m.walk()}
    return sorted((name[e.source], name[e.target]) for e in m.edges if e.flow == flow)


def test_guests_sit_inside_their_node_and_columns_follow_the_kind():
    m = build()
    assert [c.label for c in box(m, "pve1").children] == ["apps", "twin", "twin"]
    assert box(m, "Visitors").column == model.INTERNET
    assert box(m, "Cloudflare").column == model.EDGE
    assert box(m, "vault").column == model.STORAGE
    assert box(m, "pve1").column == model.HOMELAB


def test_traefik_is_drawn_in_ingress_and_not_counted_again():
    m = build()
    proxy = box(m, "proxy")
    assert (proxy.column, proxy.summary) == (model.INGRESS, "on apps")
    front = box(m, model.PUBLISHED)
    assert [name for name, _, _ in front.apps] == ["web"]
    assert box(m, "apps").apps == [] and box(m, "apps").summary == "1 app"
    assert ("proxy", model.PUBLISHED) in lines(m, "web")


def test_overview_override_pulls_an_app_out_of_its_machine():
    m = build(overview=["apps/web"])
    assert box(m, "web").column == model.INGRESS
    assert box(m, "apps").apps == []


def test_backups_are_one_line_per_node_and_target():
    assert lines(build(), "backup") == [("pve1", "vault")]


def test_storage_that_nothing_is_backed_up_to_is_left_out():
    inv = inventory(r.Storage("proxmox", "templates", "nfs", server="10.0.0.20"))
    assert "templates" not in [i.label for i in build(inv).walk()]


def test_picking_a_hostname_lights_the_path_to_the_backup():
    m = build()
    name = {i.id: i.label for i in m.walk()}
    entry = next(e for e in m.entries if e["label"] == "web.example.test")
    expected = {"Visitors", "Cloudflare", "proxy", model.PUBLISHED, "apps", "vault"}
    assert {name[b] for b in entry["boxes"]} == expected
    app = next(e for e in m.entries if e["label"] == "web (apps)")
    assert set(entry["edges"]) <= set(app["edges"])


def test_a_guest_left_out_of_the_job_has_no_backup_path():
    twins = [i for i in build().walk() if i.label == "twin"]
    backed = [any(head == "Backed up to" for head, _ in t.details) for t in twins]
    assert sorted(backed) == [False, True]


def test_hidden_records_never_appear():
    m = build(hide=["apps/web", "vault"])
    said = [i.label for i in m.walk()] + [n for i in m.walk() for n, _, _ in i.apps]
    assert "vault" not in said
    assert [n for n in said if n == "web"] == ["web"]  # only the one on the other host


def test_stale_source_marks_its_boxes():
    inv = inventory()
    inv["sources"]["proxmox"] = {"status": "stale", "read": "T0", "error": "OSError"}
    assert box(build(inv), "pve1").stale == "T0"


def test_a_name_cloudflare_does_not_know_stays_on_the_lan():
    inv = inventory()
    inv["records"]["route"] = [
        r.as_dict(r.Route("traefik", "ingress", "lan.example.test", ["http://172.20.0.3:80"]))
    ]
    said = [i.label for i in build(inv).walk()]
    assert "Visitors" not in said and "Cloudflare" not in said


def test_a_machine_with_no_drawn_line_is_left_out():
    inv = inventory(
        r.Host("unifi", "nas", "client", addresses=["10.0.0.30"]),
        r.Storage("proxmox", "templates", "nfs", server="10.0.0.30"),
        r.Route("cloudflare", "dns", "blog.example.test", ["someone.github.io"]),
    )
    said = [i.label for i in build(inv).walk()]
    assert "nas" not in said and "someone.github.io" not in said


def test_a_stale_docker_host_marks_its_guest():
    inv = inventory()
    inv["sources"]["dockhand"] = {"status": "stale", "read": "T0", "error": "OSError"}
    assert box(build(inv), "apps").stale == "T0"


def test_box_ids_carry_no_names():
    inv = inventory(container("apps", "secret.example.test"))
    assert all(i.id.startswith("box:") for i in build(inv).walk())


def test_picking_a_node_lights_its_guests_and_their_backups():
    m = build()
    name = {i.id: i.label for i in m.walk()}
    entry = next(e for e in m.entries if e["label"] == "pve1")
    assert {name[b] for b in entry["boxes"]} == {
        "pve1", "apps", model.PUBLISHED, "twin", "vault"}
    assert {e.id for e in m.edges if e.flow == "backup"} & set(entry["edges"])


def test_a_pinned_app_path_carries_on_through_its_host_to_the_backup():
    m = build()
    name = {i.id: i.label for i in m.walk()}
    entry = next(e for e in m.entries if e["label"] == "proxy")
    assert {name[b] for b in entry["boxes"]} == {"proxy", "apps", "vault"}


def test_web_lines_go_through_the_traefik_host_the_linker_uses():
    inv = inventory(
        r.Host("dockhand", "aaa", "docker-host"),
        container("aaa", "a-proxy", image="traefik:v3"),
    )
    m = build(inv, traefik_host="apps")
    assert ("proxy", model.PUBLISHED) in lines(m, "web")
    assert not [pair for pair in lines(m, "web") if "a-proxy" in pair]


def test_a_target_with_its_own_job_still_shows_where_it_is_stored():
    inv = inventory(
        r.Host("unifi", "nas", "client", addresses=["10.0.0.30"]),
        r.Storage("proxmox", "offsite", "nfs"),
    )
    inv["records"]["storage"][0]["server"] = "10.0.0.30"
    m = build(inv, links=[{"from": "vault", "to": "offsite", "kind": "backs-up"}])
    name = {i.id: i.label for i in m.walk()}
    entry = next(e for e in m.entries if e["label"] == "web (apps)")
    assert {"nas", "offsite"} <= {name[b] for b in entry["boxes"]}


def test_what_traefik_does_not_publish_stays_outside_its_box():
    m = build(inventory(container("apps", "db", ip="172.20.0.9")))
    assert [n for n, _, _ in box(m, "apps").apps] == ["db"]
    assert [n for n, _, _ in box(m, model.PUBLISHED).apps] == ["web"]
