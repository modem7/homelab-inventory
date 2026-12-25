"""The counts copy may be published: it says how much there is, never where the weak side is."""

import json
import re

import pytest
from sample import container, inventory
from test_share import checkout

from homelab_inventory import build, demo, store
from homelab_inventory import records as r
from homelab_inventory.diagram import model, publish, redact, write

NEVER = ("sign-in here", "sign-in recorded", "port forward", "tunnel", "allow list", "left out",
         "no backup", "exposed", "check:", "missing", "bypass", "go round", "off:", "amber",
         "not verified", "same hardware", "example gateway", "example switch",
         "example access point")  # fmt: skip
# The products that have a card or a line of their own.
PLUMBING = {"traefik", "crowdsec", "authentik"}
OURS = {"Visitors", "Cloudflare", "Traefik", "CrowdSec", "Machines without containers"}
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
        assert box["label"] in OURS or re.fullmatch(r"server \d+", box["label"])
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
    assert {head for head, _ in boxes["s-box:apps"]["details"]} == {"Purpose"}
    assert boxes["s-box:data"]["details"] == [["App databases", "5 databases"]]
    assert boxes["s-box:backup"]["details"] == []
    assert "places the servers are copied to" in page


def test_the_overview_keeps_labels_and_lines_only(tmp_path):
    page = page_of(rendered(tmp_path))
    data = block(page)["overview"]
    assert data["entries"] == []
    assert all(b["details"] == [] and b["apps"] == [] for b in data["boxes"].values())
    machines = [b["label"] for b in data["boxes"].values() if b["label"] not in OURS]
    assert all(re.fullmatch(r"server \d+", label) for label in machines)
    # Numbered from 1 with no gaps, which would count the machines that are not drawn.
    numbers = {int(label.split()[1]) for label in machines}
    assert numbers == set(range(1, len(numbers) + 1))
    backups = {i for i in data["boxes"] if i.startswith("o-box:backup")}
    lines = re.findall(r'data-to="([^"]*)" data-kind="backup"', page)
    assert len(backups) == 3 and set(lines) == backups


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
        assert box["label"] in OURS or re.fullmatch(r"server \d+", box["label"])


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


@pytest.mark.parametrize("browser", [True, False])
def test_an_old_picture_of_a_tab_that_is_gone_is_deleted(tmp_path, monkeypatch, browser):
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
    assert not (share / "share-counts-access.png").exists()
    assert (share / "share-counts-summary.png").exists() and (share / "share-summary.png").exists()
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
