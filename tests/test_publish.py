# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""The counts copy may be published: it says how much there is, never where the weak side is."""

import json
import re

import pytest
from sample import container, inventory
from test_share import AWKWARD, awkward, checkout

from homelab_inventory import build, demo, store
from homelab_inventory import records as r
from homelab_inventory.diagram import model, publish, redact, write

NEVER = ("sign-in here", "sign-in recorded", "port forward", "tunnel", "allow list", "left out",
         "no backup", "exposed", "check:", "missing", "bypass", "go round", "off:", "amber",
         "not verified", "same hardware", "example gateway", "example switch",
         "example access point")  # fmt: skip
# The products that have a card or a line of their own.
PLUMBING = {"traefik", "crowdsec", "authentik"}
OURS = {"Visitors", "Cloudflare", "Traefik", "CrowdSec", "Other guests"}
ALIAS = re.compile(r"server [A-Z]+|guest [A-Z]+\d+")
# Names in the sample that the page also uses as words of its own.
OUR_WORDS = {"apps", "web", "proxy"}


def block(page) -> dict:
    return json.loads(re.search(r'id="data">(.*?)</script>', page, re.DOTALL)[1])


def visible(page) -> str:
    """The text a visitor can see: no style, script or markup."""
    body = re.sub(r"<(style|script).*?</\1>", " ", page, flags=re.DOTALL)
    said = re.findall(r'(?:placeholder|aria-label|value|data-filter)="([^"]*)"', body)
    return "\n".join([re.sub(r"<[^>]+>", "\n", body), *said])


def all_said(page) -> str:
    """Visible text and the JSON block, without the box ids (our own, such as o-box:server5)."""
    data = json.dumps(block(page), ensure_ascii=False)
    return (visible(page) + "\n" + re.sub(r"[a-z]-box:\w+", "", data)).casefold()


def names(inv) -> set:
    records = inv["records"]
    found = {row["name"] for kind in ("host", "guest", "container", "storage")
             for row in records[kind]}  # fmt: skip
    found |= {c["host"] for c in records["container"]}
    return {n.casefold() for n in found} - PLUMBING


def rendered(tmp_path, inv=None, overrides=""):
    """The share folder after `render`: of the demo, or of the sample checkout."""
    if inv is None:
        errors, _ = demo.create(tmp_path)
        assert errors == []
        return tmp_path / "generated/share"
    docs, _ = checkout(tmp_path, overrides)
    store.save(docs / "generated/inventory.json", inv)
    errors, _ = build.render(docs)
    assert errors == []
    return docs / "generated/share"


def ours(box) -> bool:
    """One of our own words, or the box that counts the backups."""
    return box["label"] in OURS or bool(re.fullmatch(r"Backups · \d+ places?", box["label"]))


def drawn(page) -> str:
    """The boxes and lines of the page: no style, script or data."""
    return re.sub(r"<(style|script).*?</\1>", " ", page, flags=re.DOTALL)


def page_of(share) -> str:
    return (share / "share-counts.html").read_text(encoding="utf-8")


def busy():
    """The sample with an exposed app, a stopped one, a device and a backup on its own server."""
    return inventory(
        r.Host("unifi", "Hallway", "network-device", model="Example Switch 8", state="online"),
        r.Guest("proxmox", "sleeper", "vm", vmid=104, node="pve1", state="stopped"),
        container("apps", "app-db", image="postgres:17"),
        container("apps", "blocker", image="example/crowdsec:1"),
        container("edge", "shelly", ports=["2222->22/tcp"]),
        r.Route("unifi", "port-forward", "Shell", ["10.0.0.20:8080"], entry="home-wan:8080/tcp"),
        r.Job("proxmox", "weekly", storage="cellar", schedule="sun 02:15", guests=[100]),
        r.Storage("proxmox", "cellar", "nfs", server="cellar.example.test"),
    )


@pytest.mark.parametrize("which", ["demo", "sample"])
def test_nothing_that_helps_an_attacker_is_in_the_page(tmp_path, which):
    inv = demo.inventory() if which == "demo" else busy()
    page = page_of(rendered(tmp_path, None if which == "demo" else inv, "own_login: [nobody]\n"))
    said = all_said(page)
    for words in NEVER:
        assert words not in said, words
    assert not re.search(r"\b\d\d\.\d\d\b", said)  # a backup time
    for name in names(inv) - OUR_WORDS:
        assert not re.search(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", said), name
    assert re.findall(r'<button data-view="(\w+)"', page) == ["summary", "overview"]
    data = block(page)
    for box in data["overview"]["boxes"].values():
        assert ours(box) or ALIAS.fullmatch(box["label"])
    assert data["order"] == ["summary", "overview"] and "access" not in data
    for mark in ("s-flag", "s-warn", "s-bad", "s-bypass", "e-flag", 'data-kind="forward"',
                 'data-kind="tunnel', "o-box:router"):  # fmt: skip
        assert mark not in page.split("</style>", 1)[1].split("<script>")[0], mark


def test_the_demo_figures_and_cards(tmp_path):
    page = page_of(rendered(tmp_path))
    figures = re.findall(r'<li class="(.*?)"><b>(.*?)</b> (.*?)</li>', page)
    records = demo.inventory()["records"]
    assert figures == [("", str(len(records["container"])), "containers"),
                       ("", "14", "apps reachable from outside"),
                       ("", "3", "backup places")]  # fmt: skip
    boxes = block(page)["summary"]["boxes"]
    door = dict(boxes["s-box:door"]["details"])
    assert list(door) == ["Cloudflare", "Traefik", "Authentik", "CrowdSec"]
    assert door["CrowdSec"] == "runs here to block bad visitors"
    assert boxes["s-box:apps"]["details"] == []  # no list by purpose: most would be "Other"
    assert 'class="s-chip' not in page
    assert boxes["s-box:data"]["details"] == [["App databases", "5 databases"]]
    assert boxes["s-box:backup"]["details"] == []
    assert "places the servers are copied to" in page


def test_the_overview_keeps_labels_and_lines_only(tmp_path):
    page = page_of(rendered(tmp_path))
    data = block(page)["overview"]
    assert data["entries"] == []
    assert all(b["details"] == [] and b["apps"] == [] for b in data["boxes"].values())
    machines = [b["label"] for b in data["boxes"].values() if not ours(b)]
    assert all(ALIAS.fullmatch(label) for label in machines)
    # No gaps in the letters or numbers: a gap would count the machines that are not drawn.
    servers = sorted(n.split()[1] for n in machines if n.startswith("server "))
    assert servers == [chr(ord("A") + i) for i in range(len(servers))]
    for letter in servers:
        guests = sorted(int(n.split()[1][1:]) for n in machines if n.startswith(f"guest {letter}"))
        assert guests == list(range(1, len(guests) + 1))


def test_backups_are_one_box_on_one_line(tmp_path):
    page = page_of(rendered(tmp_path))
    boxes = block(page)["overview"]["boxes"]
    assert [b["label"] for i, b in boxes.items() if "backup" in i] == ["Backups · 3 places"]
    lines = re.findall(r'data-from="([^"]*)" data-to="([^"]*)" data-kind="backup">(.*?)<', page)
    assert lines == [("o-box:all", "o-box:backup1", "copies")]
    assert drawn(page).count('data-node="o-box:all"') == 1


def stored(*stores):
    """A homelab that is copied to these storages, each on a machine of its own."""
    rows = []
    for n, store_ in enumerate(stores):
        rows += [r.Storage("proxmox", store_, "nfs", server=f"keep{n}.example.test"),
                 r.Job("proxmox", f"job{n}", storage=store_, schedule="sun 02:15", guests=[100])]
    inv = inventory(*rows)
    inv["records"]["job"] = [j for j in inv["records"]["job"] if j["storage"] != "vault"]
    return inv


@pytest.mark.parametrize("stores, said", [(["cellar"], "1 place"),
                                          (["attic", "cellar"], "2 places")])  # fmt: skip
def test_the_backup_box_says_how_many_places(tmp_path, stores, said):
    page = page_of(rendered(tmp_path, stored(*stores)))
    assert f"<b class=\"fixed\">Backups · {said}</b>" in page
    assert f"<b>{len(stores)}</b> backup {said.split()[1]}" in page
    for name in stores:
        assert name not in all_said(page)


def test_two_storages_on_one_machine_are_one_place(tmp_path):
    inv = stored("attic", "cellar")
    inv["records"]["host"].append(r.as_dict(
        r.Host("unifi", "keeper", "client", addresses=["10.0.0.60"], macs=["00:00:5e:00:53:09"])))
    for row in inv["records"]["storage"]:
        row["server"] = "10.0.0.60"
    page = page_of(rendered(tmp_path, inv))
    assert "Backups · 1 place<" in page and "<b>1</b> backup place<" in page


def test_no_backup_draws_no_box_and_no_line(tmp_path):
    page = page_of(rendered(tmp_path, stored()))
    assert not [i for i in block(page)["overview"]["boxes"] if "backup" in i]
    assert 'data-kind="backup"' not in page and "o-box:all" not in page
    assert "Backups ·" not in page


@pytest.mark.parametrize("kind", ["docker", "guest"])
def test_a_name_the_cleaner_would_cut_is_a_server_too(tmp_path, kind):
    plain = block(page_of(rendered(tmp_path / "plain", inventory())))["overview"]["boxes"]
    rows = awkward(kind)
    page = page_of(rendered(tmp_path / "awkward", inventory(*rows)))
    boxes = block(page)["overview"]["boxes"]
    assert len(boxes) >= len(plain) + len(AWKWARD)
    labels = [b["label"] for b in boxes.values() if not ours(b)]
    assert all(ALIAS.fullmatch(label) for label in labels), labels
    said = all_said(page)
    for left in ("cedar", "rack", "[mac]", "[address]", "[name]"):
        assert left not in said


def test_a_label_that_is_no_alias_stops_the_write(tmp_path, monkeypatch):
    """What the cleaner leaves of "Rack port 12" is no whole name, so no other check finds it."""
    docs, _ = checkout(tmp_path)
    store.save(docs / "generated/inventory.json", inventory(
        r.Guest("proxmox", "Rack port 12", "vm", vmid=150, node="pve1"),
        container("Rack port 12", "thing")))  # fmt: skip
    monkeypatch.setattr(redact, "renamer", lambda rules: str)
    monkeypatch.setattr(redact, "leaks", lambda *args: [])
    problems = write.share(docs, docs / "generated/share", committed=True, warnings=[])
    assert "counts copy not written" in problems[0]
    assert not (docs / "generated/share").exists()


def test_the_overview_does_not_say_what_comes_through_a_tunnel(tmp_path):
    """The sample publishes one app on "edge", through the tunnel only."""
    share = rendered(tmp_path, busy())
    assert "published" in (share / "share.html").read_text(encoding="utf-8")
    page = page_of(share)
    assert "published" not in all_said(page)
    captions = re.findall(r'<small class="fixed">(.*?)</small>', drawn(page))
    assert captions
    assert all(re.fullmatch(r"\d+ (container|guest)s?", c) for c in captions)


def test_the_ids_do_not_show_that_something_was_dropped(tmp_path):
    for inv in (None, busy()):
        page = page_of(rendered(tmp_path / ("demo" if inv is None else "sample"), inv))
        ids = list(block(page)["overview"]["boxes"])
        for prefix in ("o-box:server", "o-box:backup", "o-box:"):
            found = [int(m[1]) for i in ids if (m := re.fullmatch(rf"{prefix}(\d+)", i))]
            assert found == list(range(1, len(found) + 1)), prefix


@pytest.mark.parametrize("kind", ["guest", "host", "storage", "container", "traefik", "docker"])
@pytest.mark.parametrize("name", ["server", "server1", "Server 1"])
def test_a_real_name_like_the_label_does_not_leak_or_stop_the_write(tmp_path, kind, name):
    rows = {
        "guest": [r.Guest("proxmox", name, "vm", vmid=150, node="pve1")],
        "host": [r.Host("unifi", name, "network-device", model="Example Switch 8")],
        "storage": [r.Storage("proxmox", name, "nfs", server="cellar.example.test"),
                    r.Job("proxmox", "weekly", storage=name, schedule="sun 02:15", guests=[100])],
        "container": [container("apps", name)],
        "traefik": [container("apps", name, image="traefik:v3")],
        "docker": [container(name, "thing")],
    }[kind]  # fmt: skip
    page = page_of(rendered(tmp_path, inventory(*rows)))
    boxes = block(page)["overview"]["boxes"]
    for box in boxes.values():
        assert ours(box) or ALIAS.fullmatch(box["label"])


def test_an_unknown_detail_field_or_card_is_dropped():
    """A head added later stays out until somebody allows it."""
    card = model.Item("s-box:door", "Front door", 3, fixed=True, note="n", tone="bad",
                      sub="s", figure="4", caption="ask you to sign in here first",
                      details=[("Traefik", "passes on. And a gap."), ("New", "x")])  # fmt: skip
    extra = model.Item("s-box:new", "Brand new card", 3, details=[("Traefik", "x")])
    old = model.Model([card, extra], [], [{"label": "x", "box": card.id}])
    old.totals = {"containers": 2, "apps": 1, "databases": 0, "places": 1}
    new = publish.publish("summary", old)
    assert [i.id for i in new.items] == ["s-box:door"]
    kept = new.items[0]
    assert kept.details == [("Traefik", "passes on")]
    assert (kept.note, kept.tone, kept.sub, kept.figure, kept.caption) == ("", "", "", "", "")
    assert new.entries == []


def test_a_source_that_is_down_is_not_named(tmp_path):
    inv = busy()
    inv["sources"]["cloudflare"] = {"status": "stale", "read": "T0", "error": "OSError: refused"}
    docs, _ = checkout(tmp_path)
    store.save(docs / "generated/inventory.json", inv)
    build.render(docs)
    share = docs / "generated/share"
    assert "Not read this time" in (share / "share.html").read_text(encoding="utf-8")
    said = all_said(page_of(share))
    assert "not read this time" not in said and "refused" not in said
    assert "some figures may be old" in said


def test_the_captions_hold_for_any_guest_and_a_proxied_front_door(tmp_path):
    page = page_of(rendered(tmp_path))
    assert "virtual machine" not in drawn(page)
    assert "Machines without containers" not in page
    assert "DNS and proxy" in drawn(page)


APP = "app.example.test"
WEB = ("ingress", APP, "traefik")


@pytest.mark.parametrize(
    "routes, said",
    [
        ([("dns", APP, "proxied"), WEB], True),
        ([("dns", APP, "proxied"), ("tunnel", APP, "lab")], True),
        ([("dns", "*.example.test", "proxied"), WEB], True),
        ([("dns", APP, ""), WEB], False),
        ([("dns", "*.example.test", "proxied"), ("dns", APP, ""), WEB], False),
        # Proxied, but not in front of anything here.
        ([("dns", "blog.example.test", "proxied"), WEB], False),
        # A tunnel may be called anything.
        ([("tunnel", APP, "proxied")], False),
    ],
)
def test_a_proxy_is_claimed_only_in_front_of_a_web_route(routes, said):
    rows = [{"kind": kind, "name": name, "via": via} for kind, name, via in routes]
    assert write._proxied(rows) is said


def test_the_front_door_does_not_say_there_is_no_proxy(tmp_path, monkeypatch):
    monkeypatch.setattr(write, "_proxied", lambda routes: False)
    said = drawn(page_of(rendered(tmp_path)))
    assert '<b class="fixed">Cloudflare</b><span class="fixed">DNS</span>' in said


def test_servers_get_letters_and_their_guests_get_numbers():
    def box(label, children=(), fixed=False):
        return model.Item(f"x:{label}", label, "home", fixed=fixed, children=list(children))

    hosts = [box(f"server-{n}") for n in range(1, 28)]
    hosts[0].children = [box("vm-1"), box("Other guests", fixed=True), box("vm-2")]
    hosts[1].children = [box("vm-3")]
    aliases = [h.label for h in hosts] + ["vm-1", "vm-2", "vm-3"]
    publish.number([model.Model(hosts, [], [])], aliases)
    assert [i.label for i in hosts[0].children] == ["guest A1", "Other guests", "guest A2"]
    assert [i.label for i in hosts[1].children] == ["guest B1"]
    assert [hosts[n].label for n in (0, 1, 25, 26)] == [
        "server A", "server B", "server Z", "server AA"]  # fmt: skip


def test_the_overview_says_the_names_are_made_up(tmp_path):
    assert publish.MADE_UP in drawn(page_of(rendered(tmp_path)))


def test_only_the_counts_pictures_are_taken_as_stills(tmp_path, monkeypatch):
    docs, _ = checkout(tmp_path)
    asked = []
    monkeypatch.setattr(write, "node", asked.append)
    assert write.share(docs, docs / "generated/share", committed=True, warnings=[]) == []
    stills = [(c["prefix"], c["still"]) for c in asked]
    assert stills == [("share-", False), ("share-counts-", True)]


@pytest.mark.parametrize("browser", [True, False])
def test_old_pictures_of_the_counts_copy_are_deleted(tmp_path, monkeypatch, browser):
    docs, _ = checkout(tmp_path)
    share = docs / "generated/share"
    share.mkdir(parents=True)
    for name in ("share-counts-access.png", "share-counts-summary.png", "share-summary.png"):
        (share / name).write_bytes(b"old")
    asked = []

    def node(command):
        asked.append(command)
        if not browser:
            raise write.NodeError("no Chromium")

    monkeypatch.setattr(write, "node", node)
    assert write.share(docs, share, committed=True, warnings=[]) == []
    assert list(share.glob("share-counts-*.png")) == []
    assert (share / "share-summary.png").exists()
    if browser:
        assert asked[1]["tabs"] == ["summary", "overview"]


def test_the_other_copies_keep_what_the_counts_copy_drops(tmp_path):
    share = rendered(tmp_path)
    page = (share / "share.html").read_text(encoding="utf-8")
    said = all_said(page)
    for words in ("no sign-in recorded", "port forward", "tunnel", "left out", "off:", "cedar",
                  "not verified", "check:"):  # fmt: skip
        assert words in said, words
    assert re.findall(r'<button data-view="(\w+)"', page) == [
        "summary", "access", "networks", "overview", "every"]  # fmt: skip


def test_a_name_left_over_still_stops_the_counts_copy(tmp_path, monkeypatch):
    docs, _ = checkout(tmp_path)
    monkeypatch.setattr(redact, "renamer", lambda rules: str)
    problems = write.share(docs, docs / "generated/share", committed=True, warnings=[])
    assert "counts copy not written" in problems[0]
    assert not (docs / "generated/share").exists()


# Invented: one shaped like a host, one dotted, one with a user and a path.
DECLARED = ("attic-nas", "repo7.borghost.example.org", "ssh://u77@vaulted.example.net/./repo")


def declared(*names) -> str:
    return "backup_places:\n" + "".join(f"  - {json.dumps(n)}\n" for n in names)


@pytest.mark.parametrize("jobs", [True, False])
def test_declared_backup_places_are_counted_and_never_named(tmp_path, jobs):
    inv = stored(*(["cellar"] if jobs else []))
    share = rendered(tmp_path, inv, declared(*DECLARED))
    page, total = page_of(share), len(DECLARED) + jobs
    assert f"Backups · {total} places<" in page and f"<b>{total}</b> backup places<" in page
    assert page.count('data-kind="backup"') == 1
    other = (share / "share.html").read_text(encoding="utf-8")
    assert "3 other places" in other
    main = (share.parent / "diagram.html").read_text(encoding="utf-8")
    for name in DECLARED:
        assert name in main
    for text in (page, other):
        for part in ("attic", "repo7", "borghost", "u77", "vaulted"):
            assert part not in text.casefold(), part


@pytest.mark.parametrize("hide, keep", [((), ()), (("machine-names",), ()),
                                        ((), ("addresses", "public-names"))])  # fmt: skip
def test_share_by_hand_names_no_declared_place(tmp_path, hide, keep):
    docs, out = checkout(tmp_path, declared(*DECLARED))
    assert write.share(docs, out, keep=keep, hide=hide) == []
    for name in ("share.html", "share.svg"):
        text = (out / name).read_text(encoding="utf-8").casefold()
        for part in ("attic", "repo7", "borghost", "u77", "vaulted"):
            assert part not in text, part


def test_a_declared_place_that_is_known_or_repeated_counts_once(tmp_path):
    page = page_of(rendered(tmp_path, stored("cellar"),
                            declared("CELLAR", "Attic-NAS", "attic-nas", " attic-nas ")))
    assert "Backups · 2 places<" in page


def test_declared_places_say_nothing_about_what_is_covered(tmp_path):
    def card(text, folder):
        share = rendered(tmp_path / folder, stored("cellar"), text)
        main = (share.parent / "diagram.html").read_text(encoding="utf-8")
        return block(main), main

    before, plain = card("", "a")
    after, main = card(declared("attic-nas"), "b")
    old, new = (d["summary"]["boxes"].pop("s-box:backup")["details"] for d in (before, after))
    assert before == after  # no other box, on any tab
    assert [d for d in new if d not in old] == [
        ["Also copied to", "attic-nas. That makes 2 places. Which machines are copied there "
                           "is not recorded."]]  # fmt: skip
    assert [d for d in new if d in old] == old
    figures = r'<ul class="s-figures.*?</ul>'
    assert re.search(figures, main)[0] == re.search(figures, plain)[0]
    assert "attic-nas and cellar" in main
