# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""The Summary tab: every figure comes from the inventory, and share copies check it."""

import re

import pytest
from sample import container, empty_overrides, inventory
from test_share import checkout, said

from homelab_inventory import overrides
from homelab_inventory import records as r
from homelab_inventory.diagram import redact, summary, write
from homelab_inventory.link import link


def made(inv, purposes=None, **values):
    graph = link(inv["records"], empty_overrides(**values))
    return summary.summary(inv, graph, purposes or {})


def cards(model):
    return {item.id.removeprefix("s-box:"): item for item in model.items}


def details(card):
    return "\n".join(f"{head}: {text}" for head, text in card.details)


def test_summary_is_the_first_tab_and_open_by_default():
    page = write.diagram(inventory(), link(inventory()["records"], empty_overrides()), {})
    html = page["diagram.html"]
    assert html.index('data-view="summary" aria-pressed="true"') < html.index('data-view="access"')
    assert '<div data-pane="summary">' in html
    assert '<div data-pane="access" hidden>' in html
    assert '<body class="summary">' in html


def test_figures_are_counted_from_the_inventory():
    model = made(inventory())
    figures = [(number, text) for _, number, text in model.figures]
    assert figures[0] == ("3 of 3", "containers running")
    assert figures[3] == ("2 of 3", "virtual machines with a backup scheduled")
    assert cards(model)["backup"].figure == "2/3"


def test_a_stopped_container_is_not_counted_as_running():
    stopped = r.Container("dockhand", "apps", "old", image="x/y", state="exited")
    number = made(inventory(stopped)).figures[0]
    assert number[:2] == ("warn", "3 of 4")


def test_a_machine_with_no_backup_is_flagged():
    card = cards(made(inventory()))["backup"]
    assert card.tone == "bad" and "1 machine has no backup" in card.note
    assert "twin" in details(card)


def test_a_machine_left_out_of_one_copy_is_named():
    second = r.Job("proxmox", "weekly", node="pve1", storage="attic", all_guests=True)
    card = cards(made(inventory(second, r.Storage("proxmox", "attic", "cifs"))))["backup"]
    assert card.tone == "warn" and card.note == "twin is only backed up to attic"


def test_a_copy_on_the_same_hardware_is_found_from_the_data():
    rows = [
        r.Guest("proxmox", "nas", "vm", vmid=103, node="pve1", addresses=["10.0.0.30"]),
        r.Storage("proxmox", "share", "cifs", server="10.0.0.30"),
        r.Job("proxmox", "weekly", node="pve1", storage="share", all_guests=True),
    ]
    card = cards(made(inventory(*rows)))["backup"]
    assert "same hardware" in details(card)
    assert "same hardware" not in details(cards(made(inventory()))["backup"])


def test_an_app_reached_two_ways_counts_once_at_its_most_exposed():
    forward = r.Route("unifi", "port-forward", "Web", ["10.0.0.20:8080"], entry="wan:8080/tcp")
    model = made(inventory(forward))
    apps = cards(model)["apps"]
    total = int(apps.figure)
    assert total == sum(count for _, count in apps.chips)
    listed = [text for head, text in apps.details if head == "Purpose"]
    assert sum(len(t.split(": ", 1)[1].split(", ")) for t in listed) == total
    before = made(inventory())
    assert total == int(cards(before)["apps"].figure)  # "web" was already counted
    assert int(model.figures[2][1]) == int(before.figures[2][1]) + 1  # now as exposed


@pytest.mark.parametrize(
    ("name", "image", "group"),
    [
        ("Paperless", "example/paperless-ngx", "Documents, notes and links"),
        ("Immich (Edge)", "example/immich-server", "Files and photos"),
        ("HomeAssistant", "", "Home and everyday tools"),
        ("Vaultwarden", "example/vaultwarden", "Sign-in and passwords"),
        ("Crowdsec_Dashboard", "", "Security"),
        ("traefik.example.test", "", "Running the homelab"),
        ("DNS-Pihole-Primary", "", "Running the homelab"),
        ("mystery", "example/app", "Other"),
    ],
)
def test_purposes_are_worked_out_from_names_and_images(name, image, group):
    assert summary.purpose(name, image, {}) == group


def test_an_override_corrects_a_purpose():
    assert summary.purpose("Mystery (Edge)", "", {"mystery": "Games"}) == "Games"


def test_purposes_in_overrides_must_map_text_to_text(tmp_path):
    path = tmp_path / "overrides.yml"
    path.write_text("purposes:\n  web: Games\n", encoding="utf-8")
    assert overrides.load(path)[0]["purposes"] == {"web": "Games"}
    path.write_text("purposes:\n  web: [Games]\n", encoding="utf-8")
    with pytest.raises(overrides.OverrideError):
        overrides.load(path)


def test_share_cleans_the_summary(tmp_path):
    docs, out = checkout(tmp_path, "purposes:\n  web: web.example.test things\n")
    assert write.share(docs, out, hide=["machine-names"]) == []
    page = (out / "share.html").read_text(encoding="utf-8")
    pane = page[page.index('<div data-pane="summary"') : page.index('<div data-pane="access"')]
    assert "web things" in pane and "example.test" not in pane
    assert "twin" not in said(out) and "pve1" not in said(out)


def test_a_leak_only_in_the_summary_stops_the_write(tmp_path, monkeypatch):
    docs, out = checkout(tmp_path)
    real = redact.apply

    def skip_summary(model, rules):
        ours = model.items and model.items[0].id.startswith("s-box:")
        return model if ours else real(model, rules)

    monkeypatch.setattr(redact, "apply", skip_summary)
    problems = write.share(docs, out, hide=["machine-names"])
    assert problems and "not written" in problems[0]
    assert any("twin" in p for p in problems)
    assert not out.exists()


def test_html_text_reads_data_and_skips_our_words():
    text = redact.html_text('<p class="x fixed">ours <b>too</b></p><p>a <b>b</b> c</p>')
    assert "ours" not in text and "too" not in text
    assert "".join(text.split()) == "abc"


def test_database_containers_are_listed():
    data = cards(made(inventory(container("apps", "store-db", image="mariadb:11"))))["data"]
    assert "store-db" in details(data)


def test_an_app_with_its_own_sign_in_is_not_flagged():
    inv = inventory()
    graph = link(inv["records"], empty_overrides())
    before = summary.summary(inv, graph, {})
    open_apps = [t for h, t in cards(before)["door"].details if h == "No sign-in recorded"]
    assert not open_apps  # with no list, nothing is claimed either way
    after = summary.summary(inv, graph, {}, own_login=["Web"])
    door = cards(after)["door"]
    assert "web" in "".join(t for h, t in door.details if h == "Sign in inside the app")
    number = int(before.figures[1][1].split()[0])
    assert after.figures[1][1].split()[0] == str(number - 1)
    assert "no sign-in recorded" in after.figures[1][2]


def test_an_app_open_on_purpose_is_not_flagged():
    inv = inventory()
    graph = link(inv["records"], empty_overrides())
    before = summary.summary(inv, graph, {})
    after = summary.summary(inv, graph, {}, public=["Web"])
    door = cards(after)["door"]
    assert "web" in "".join(t for h, t in door.details if h == "Public, read-only")
    number = int(before.figures[1][1].split()[0])
    assert after.figures[1][1].split()[0] == str(number - 1)
    assert "no sign-in recorded" in after.figures[1][2]


def test_public_in_overrides_reaches_the_page(tmp_path):
    path = tmp_path / "overrides.yml"
    path.write_text("public:\n  - web\n", encoding="utf-8")
    written = overrides.load(path)[0]
    graph = link(inventory()["records"], empty_overrides())
    assert "Public, read-only" in write.diagram(inventory(), graph, written)["diagram.html"]
    path.write_text("public:\n  - [web]\n", encoding="utf-8")
    with pytest.raises(overrides.OverrideError):
        overrides.load(path)


@pytest.mark.parametrize("image", ["example/restic", "example/duplicati", "example/kopia"])
def test_file_backup_containers_are_named_as_not_counted(image):
    files = container("apps", "files", image=image)
    assert "File backups" in details(cards(made(inventory(files)))["backup"])
    assert "File backups" not in details(cards(made(inventory()))["backup"])


def test_a_hidden_node_is_not_named():
    rows = [
        r.Guest("proxmox", "nas", "vm", vmid=103, node="pve1", addresses=["10.0.0.30"]),
        r.Storage("proxmox", "share", "cifs", server="10.0.0.30"),
        r.Job("proxmox", "weekly", node="pve1", storage="share", all_guests=True),
    ]
    model = made(inventory(*rows), hide=["pve1"])
    said = " ".join(details(card) for card in model.items).casefold()
    assert "nas" in said and "pve1" not in said


def _contrast(one, two):
    def light(colour):
        parts = (int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5))
        r, g, b = (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    high, low = sorted((light(one), light(two)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_each_box_has_its_own_colour_and_stays_readable():
    found = re.findall(
        r"\.s-card\[data-key=(\w+)\]\{--hue:(#\w{6});--tint:(#\w{6})\}", summary.STYLE
    )
    assert [key for key, _, _ in found] == ["people", "door", "apps", "data", "backup"]
    assert len({hue for _, hue, _ in found}) == 5
    flag = re.search(r"\.s-flag\{[^}]*background:(#\w{6})", summary.STYLE)[1]
    for _, hue, tint in found:
        assert hue not in ("#e0a83a", "#ef6b64")  # those two mean "needs attention"
        assert _contrast("#B8B8B8", tint) >= 4.5 and _contrast("#EDEDED", tint) >= 4.5
        assert _contrast(hue, "#ffffff") >= 3  # the bar on the printed page
    for attention in ("#e0a83a", "#ef6b64"):
        assert _contrast(attention, flag) >= 4.5
