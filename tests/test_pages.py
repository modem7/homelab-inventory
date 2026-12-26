# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
from sample import empty_overrides, inventory

from homelab_inventory import pages
from homelab_inventory.link import link
from homelab_inventory.markdown import cell, table


def build(inv=None, **overrides):
    inv = inv or inventory()
    return pages.build(inv, link(inv["records"], empty_overrides(**overrides)))


def test_cells_cannot_become_markup():
    assert cell("*.a|b\nc") == "\\*.a\\|b c"
    assert cell([]) == "-"
    assert table(["A"], [], "Nothing.") == "Nothing."


def test_every_page_has_content_without_any_records():
    out = build({"sources": {}, "links": [], "records": {k: [] for k in inventory()["records"]}})
    assert sorted(out) == [
        "README.md",
        "docker-hosts.md",
        "ingress.md",
        "network.md",
        "proxmox.md",
        "unmatched.md",
    ]
    assert all(len([x for x in text.splitlines() if x]) > 1 for text in out.values())


def test_pages_show_joined_facts():
    out = build()
    assert "| 100 | apps | vm |" in out["proxmox.md"]
    assert "Machine: guest apps." in out["docker-hosts.md"]
    assert (
        "| web.example.test | direct | Traefik | https | web (apps) | auth@file |"
        in (out["ingress.md"])
    )
    assert "| HTTPS 443/tcp | home-wan | proxy (apps) |" in out["network.md"]
    assert "lost.example.test" in out["unmatched.md"]


def test_container_addresses_are_not_printed():
    assert not any("172.20." in text for text in build().values())


def test_stale_source_is_marked_on_every_page():
    inv = inventory()
    inv["sources"]["proxmox"] = {"status": "stale", "read": "T0", "error": "OSError"}
    assert all("proxmox was last read T0." in text for text in build(inv).values())


def test_hidden_records_are_left_off():
    out = build(hide=["apps/web", "web.example.test"])
    assert "| web | example/app |" not in out["docker-hosts.md"].split("## edge")[0]
    assert "web.example.test" not in out["ingress.md"]
