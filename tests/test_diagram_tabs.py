# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
import re

from sample import empty_overrides, inventory

from homelab_inventory.diagram import model, redact, tabs
from homelab_inventory.link import link

DRAWN = (("access", tabs.draw_access), ("networks", tabs.draw_networks),
         ("overview", tabs.draw_overview))


def made(key):
    inv = inventory()
    graph = model.shown(link(inv["records"], empty_overrides()))
    written = {}
    build = {"access": lambda: tabs.access(inv, graph, written),
             "networks": lambda: tabs.networks(inv, graph),
             "overview": lambda: tabs.overview(inv, graph, written)}[key]
    return inv, graph, build()


def test_each_tab_is_drawn_from_its_model_with_lines_in_the_markup():
    for key, draw in DRAWN:
        _, _, m = made(key)
        page = draw(m)
        assert f'id="{key}-sheet"' in page and 't-sheet' in page
        # No element without an end tag, and no link: the redaction reader needs both.
        assert not re.search(r"<(br|img|hr|input|meta|link)\b", page), key
        assert "href=" not in page and "<a " not in page, key


def test_no_data_sits_in_an_attribute():
    for key, draw in DRAWN:
        _, _, m = made(key)
        for attrs in re.findall(r"<[a-z0-9]+ ([^>]*)>", draw(m)):
            for value in re.findall(r'="([^"]*)"', attrs):
                assert not re.search(r"example\.test|10\.0\.", value), (key, value)


def test_a_share_copy_cleans_every_tab_and_its_popups():
    for key, draw in DRAWN:
        inv, graph, m = made(key)
        redact.apply(m, redact.rules(inv, graph))
        said = redact.model_text(m) + redact.html_text(draw(m))
        assert "web.example.test" not in said and "10.0.0.20" not in said, key


def test_no_popup_is_headed_addresses():
    for key, _ in DRAWN:
        _, _, m = made(key)
        clickable = [i for i in m.walk() if i.id.rpartition(":")[2][:1].isdigit()]
        for item in clickable:
            if item.children == [] and item.details:
                assert all(h != "Addresses" for h, _ in item.details), (key, item.label)


def test_access_apps_say_where_they_are_reached_and_what_they_are_for():
    _, _, m = made("access")
    apps = [k for i in m.items for k in i.children]
    assert apps and all(k.group for k in apps)
    heads = {h for k in apps for h, _ in k.details}
    assert {"Used for", "Protection"} <= heads and heads & {"Web address", "Reached as"}


def test_lines_are_grey_kinds_we_name_and_only_attention_is_coloured():
    for key, draw in DRAWN:
        _, _, m = made(key)
        for e in m.edges:
            assert e.tone.split(":")[0] in ("web", "tunnel", "forward", "backup"), key
        page = draw(m)
        assert not re.search(r"#e0a83a|#ef6b64", page)  # colours live in the stylesheet


def test_overview_lists_no_apps_and_its_machines_name_their_published_count():
    _, _, m = made("overview")
    servers = [i for i in m.items if i.id.startswith("o-box:server")]
    assert servers
    for server in servers:
        for machine in server.children:
            assert machine.children == []
            assert not machine.apps or machine.fixed


def _contrast(one, two):
    def light(colour):
        parts = (int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5))
        r, g, b = (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    high, low = sorted((light(one), light(two)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_text_is_readable_on_the_boxes():
    for text, ground in (("#B8B8B8", "#333333"), ("#aaaaaa", "#333333"), ("#EDEDED", "#333333"),
                         ("#e0a83a", "#262626"), ("#ef6b64", "#262626"), ("#b0b0b0", "#333333"),
                         ("#B8B8B8", "#2D2D2D"), ("#aaaaaa", "#403d47"), ("#b0b0b0", "#403d47"),
                         ("#B8B8B8", "#403d47"), ("#aaaaaa", "#3d3f42"), ("#aaaaaa", "#383f47")):
        assert _contrast(text, ground) >= 4.5, (text, ground)


def test_the_every_app_lines_look_only_inside_their_own_sheet():
    from homelab_inventory.diagram import html

    assert 'all(".e-server")' not in html.script() and 'all(".e-pill")' not in html.script()
