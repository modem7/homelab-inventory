# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
from sample import empty_overrides, inventory

from homelab_inventory.diagram import layout, model, svg
from homelab_inventory.diagram.condense import OTHER, condense
from homelab_inventory.link import link


def views(every=False):
    inv = inventory()
    full = model.build(inv, link(inv["records"], empty_overrides()))
    return full, condense(full, every)


def named(m):
    return {i.label: i for i in m.walk()}


def test_idle_guests_share_a_card_and_picking_one_lands_on_it():
    full, small = views()
    card = named(small)[OTHER]
    assert [name for name, _, _ in card.apps] == ["twin", "twin"]
    assert "twin" not in named(small)
    picks = [e for e in small.entries if e["label"] == "twin"]
    assert {e["box"] for e in picks} == {card.id}
    assert all(card.id in e["boxes"] for e in picks)
    assert "twin" in named(full)  # the full model is left as it was


def test_published_apps_join_their_host_and_nothing_points_at_a_missing_box():
    for every in (False, True):
        _, small = views(every)
        boxes = {i.id for i in small.walk()}
        lines = {e.id for e in small.edges}
        assert model.PUBLISHED not in named(small)
        assert "● web" in [name for name, _, _ in named(small)["apps"].apps]
        for e in small.edges:
            assert {e.source, e.target} <= boxes
        for entry in small.entries:
            assert entry["box"] in boxes
            assert set(entry["boxes"]) <= boxes and set(entry["edges"]) <= lines


def test_a_store_says_where_it_lives_without_a_line_back():
    full, small = views()
    stored = [e for e in full.edges if e.note == "stored on"]
    assert not [e for e in small.edges if e.note == "stored on"]
    for e in stored:
        source = next(i for i in small.walk() if i.id == e.source)
        target = next(i for i in small.walk() if i.id == e.target)
        assert source.note == ("" if source.label == target.label else f"on {target.label}")


def test_the_machine_view_reads_from_the_top_and_names_folded_guests():
    _, small = views()
    plan = layout.layout(small, every=False)
    tops = {b.item.label: b.y for b in plan.boxes}
    assert tops["Visitors"] < tops["Cloudflare"] < tops["proxy"] < tops["pve1"]
    assert ">twin</text>" in svg.draw(small, plan)


def test_web_lines_say_what_they_are():
    full, _ = views()
    notes = {e.note for e in full.edges if e.flow == "web"}
    assert {"public dns", "https", "route"} <= notes
