# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
from xml.etree import ElementTree

from sample import empty_overrides, inventory

from homelab_inventory.diagram import layout, model, svg
from homelab_inventory.link import link


def drawn(every=False):
    inv = inventory()
    m = model.build(inv, link(inv["records"], empty_overrides()))
    return m, layout.layout(m, every)


def test_columns_run_left_to_right():
    m, plan = drawn()
    top = {i.id for i in m.items}
    left = {}
    for box in plan.boxes:
        if box.item.id in top:
            left.setdefault(box.item.column, []).append(box.x)
    order = [min(left[c]) for c in sorted(left)]
    assert order == sorted(order)


def test_every_edge_gets_a_line_with_right_angles():
    m, plan = drawn()
    assert len(plan.lines) == len(m.edges)
    for _, points in plan.lines:
        for (x1, y1), (x2, y2) in zip(points, points[1:], strict=False):
            assert abs(x1 - x2) < 0.2 or abs(y1 - y2) < 0.2


def test_svg_is_well_formed_stable_and_only_moves_when_asked():
    m, plan = drawn()
    first = svg.draw(m, plan)
    ElementTree.fromstring(first)
    assert first == svg.draw(m, plan)
    assert "animateMotion" in first
    assert "animateMotion" not in svg.draw(m, plan, moving=False)


def test_every_app_drawing_names_containers():
    m, plan = drawn(every=True)
    assert ">web</text>" in svg.draw(m, plan, every=True)
