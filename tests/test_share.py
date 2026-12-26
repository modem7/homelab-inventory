# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
import re
from xml.etree import ElementTree

import pytest
from sample import container, empty_overrides, inventory

from homelab_inventory import records as r
from homelab_inventory import store
from homelab_inventory.diagram import model, redact, write
from homelab_inventory.link import link

PUBLIC = ("example.test", "web.example.test", "status.example.test")
ADDRESSES = ("10.0.0.20", "10.0.0.11", "172.20.0.3", "00:00:5e:00:53:01")


def checkout(tmp_path, overrides=""):
    (tmp_path / "docs/inventory").mkdir(parents=True)
    (tmp_path / "docs/inventory/config.yml").write_text("public_names: {}\n", encoding="utf-8")
    (tmp_path / "docs/inventory/overrides.yml").write_text(overrides, encoding="utf-8")
    store.save(tmp_path / "docs/generated/inventory.json", inventory())
    return tmp_path / "docs", tmp_path / "out"


# Names the cleaner would cut or replace: they look like an address, a port or a hostname.
AWKWARD = ("cedar:2375", "Rack port 12", "00:00:5e:00:53:44", "2001:db8::44", "10.0.0.77",
           "cedar.example.test", "8080:80", "birch 10.0.0.78", "elm.example.test:2375")  # fmt: skip


def awkward(kind) -> list:
    """Drawn machines with those names: Docker hosts or guests, each with containers."""
    rows = [container(name, "thing") for name in AWKWARD]
    for n, name in enumerate(AWKWARD):
        if kind == "guest":
            rows.append(r.Guest("proxmox", name, "vm", vmid=150 + n, node="pve1"))
        else:  # drawn once something is published from it
            rows += [r.Host("dockhand", name, "docker-host", addresses=[f"10.0.0.{100 + n}"]),
                     container(name, "shown", ports=["8080->80/tcp"]),
                     r.Route("traefik", "ingress", f"app{n}.example.test",
                             [f"http://10.0.0.{100 + n}:8080"], via="traefik",
                             entry="https")]  # fmt: skip
    return rows


def said(out):
    """The text of the share files, without the embedded font (base64 noise)."""
    texts = ""
    for path in out.iterdir():
        if path.suffix != ".png":
            text = path.read_text(encoding="utf-8")
            start, end = text.index("@font-face"), text.index("format('truetype')}")
            texts += text[:start] + text[end:]
    return texts


def test_share_writes_three_files_without_addresses_or_public_names(tmp_path):
    docs, out = checkout(tmp_path)
    assert write.share(docs, out) == []
    assert sorted(p.name for p in out.iterdir()) == ["share.html", "share.png", "share.svg"]
    assert (out / "share.png").read_bytes().startswith(b"\x89PNG")
    for value in PUBLIC + ADDRESSES:
        assert value not in said(out)
    assert "status" in said(out)  # the first label stays


def test_keep_puts_each_category_back(tmp_path):
    docs, out = checkout(tmp_path)
    assert write.share(docs, out, keep=["public-names"]) == []
    assert "web.example.test" in said(out)
    assert "10.0.0.20" not in said(out)
    assert write.share(docs, out, keep=["addresses"]) == []
    assert "10.0.0.20" in said(out)
    assert "example.test" not in said(out)


def test_hide_machine_names(tmp_path):
    docs, out = checkout(tmp_path)
    assert write.share(docs, out, hide=["machine-names"]) == []
    text = said(out)
    for name in ("pve1", "twin"):  # "twin" is only named on a shared card
        assert name not in text
    assert "node1" in text


@pytest.mark.parametrize("overrides", ["hide: oops\n", "hide: [nothing]\n"])
def test_a_hide_list_that_cannot_be_honoured_stops_the_share(tmp_path, overrides):
    docs, out = checkout(tmp_path, overrides)
    assert write.share(docs, out)
    assert not out.exists()


def test_out_inside_generated_is_refused(tmp_path):
    docs, _ = checkout(tmp_path)
    assert "generated" in write.share(docs, docs / "generated/share")[0]


def test_render_commits_the_default_copies_and_a_copy_without_service_names(tmp_path):
    from homelab_inventory import build

    docs, _ = checkout(tmp_path)
    store.save(docs / "generated/inventory.json", inventory(container("apps", "secretapp")))
    errors, _ = build.render(docs)
    assert not errors
    share = docs / "generated/share"
    names = {p.name for p in share.iterdir()}
    assert {"share.html", "share-counts.html"} <= names  # the pictures need Chromium
    assert "secretapp" in (share / "share.html").read_text(encoding="utf-8").casefold()
    counted = (share / "share-counts.html").read_text(encoding="utf-8").casefold()
    assert "secretapp" not in counted
    assert "pve1" not in counted  # machines are renamed too


def test_anything_left_over_stops_the_write(tmp_path, monkeypatch):
    docs, out = checkout(tmp_path)
    monkeypatch.setattr(redact, "apply", lambda model, rules: model)  # redaction broken
    problems = write.share(docs, out)
    assert "not written" in problems[0]
    assert not out.exists()


def test_cleaner_handles_free_text():
    rules = redact.Rules(names={"photos.example.test": "photos"}, domains={"example.test"})
    clean = redact.cleaner(rules)
    assert clean("Photos.example.test -> 10.0.0.5:8080") == "photos -> [address]"
    assert clean("HTTPS 443/tcp") == "HTTPS "
    assert clean("new.example.test") == "new"
    assert clean("10.0.0.99:8080:80") == "[address]"
    assert redact.clean_image("ghcr.io/a/b:10.0.4.1", clean) == "ghcr.io/a/b:10.0.4.1"


def redacted(inv, **options):
    graph = link(inv["records"], empty_overrides())
    rules = redact.rules(inv, graph, **options)
    return redact.apply(model.build(inv, graph), rules), rules


def test_no_port_survives_redaction():
    text = redact.model_text(redacted(inventory())[0], images=False)
    for port in ("8080", "443", "9090"):
        assert port not in text


def test_an_address_from_overrides_is_removed(tmp_path):
    link_ = "links: [{from: apps, to: edge, kind: sync, label: '10.9.9.9:8080:80'}]\n"
    docs, out = checkout(tmp_path, link_)
    assert write.share(docs, out) == []
    assert "10.9.9.9" not in said(out)


@pytest.mark.parametrize("name", ["Stra\u00dfe", "backup", "web", "apps", "Cloudflare",
                                  "docker", "node1", "docker1", "guest1", "storage1"])
def test_awkward_machine_names_are_hidden_without_refusing(tmp_path, name):
    docs, out = checkout(tmp_path)
    saved = store.load(docs / "generated/inventory.json")
    saved["records"]["host"].append(
        {"source": "dockhand", "name": name, "kind": "docker-host", "addresses": [],
         "macs": [], "aliases": [], "model": "", "state": ""}
    )  # fmt: skip
    store.save(docs / "generated/inventory.json", saved)
    assert write.share(docs, out, hide=["machine-names"]) == []
    if name == "Stra\u00dfe":
        assert name not in said(out)
    assert ">Backups and storage</text>" in said(out)  # the legend keeps our own words


def test_an_image_named_after_its_machine_does_not_stop_the_share(tmp_path):
    docs, out = checkout(tmp_path)
    inv = inventory(container("apps", "cache", image="library/twin:1"))
    store.save(docs / "generated/inventory.json", inv)
    assert write.share(docs, out, hide=["machine-names"]) == []
    assert "twin" not in said(out)


def test_two_letter_domains_keep_the_first_label():
    inv = inventory(r.Route("cloudflare", "dns", "photos.abc.io", ["home-wan"]))
    names = redacted(inv)[1].names
    assert names["photos.abc.io"] == "photos"
    assert names["example.test"] == "site"


@pytest.mark.parametrize(
    "written",
    ["2001:db8::5.", "ipv6:2001:db8::5", "source:2001:db8::5:", "mac:aa:bb:cc:dd:ee:ff",
     "ip:10.0.0.5."],
)
def test_an_address_behind_a_label_or_before_a_full_stop_is_removed(written):
    said = redact.cleaner(redact.Rules())(written)
    for part in ("db8", "aa:bb", "ee:ff", "10.0"):
        assert part not in said
    assert redact.leaks({}, inventory(), redact.Rules(), {"share.svg": written})


@pytest.mark.parametrize(
    "written", ["example.test", "*.example.test", "me.duckdns.org", "other.github.io"]
)
def test_a_domain_of_its_own_becomes_site(written):
    rules = redact.Rules(domains={"example.test"})
    assert redact.cleaner(rules)(f"see {written}") == "see site"


def test_a_shared_suffix_keeps_only_the_label_under_our_name():
    rows = [r.Route("cloudflare", "dns", "photos.me.duckdns.org", ["home-wan"])]
    assert redacted(inventory(*rows))[1].names["photos.me.duckdns.org"] == "photos"


@pytest.mark.parametrize("written", ["bücher.example.test", "shop.xn--p1ai", "пр.рф"])
def test_internationalised_names_are_found(written):
    assert redact.HOSTNAME.findall(written) == [written]


def test_a_machine_named_like_a_public_hostname_is_hidden():
    rules = redact.Rules(
        machine_names=True,
        names={"example.test": "site"},
        domains={"example.test"},
        machines={"vps.example.test": "client-1"},
    )
    assert redact.cleaner(rules)("vps.example.test") == "client-1"


def test_a_deeper_hostname_keeps_only_its_first_label():
    rules = redact.Rules(names={"example.test": "site"}, domains={"example.test"})
    assert redact.cleaner(rules)("a.b.example.test") == "a"


def test_two_names_never_share_a_replacement():
    rows = [
        r.Route("cloudflare", "dns", name, ["home-wan"])
        for name in ("photos.example.test", "photos.other.test", "photos-2.example.test")
    ]
    names = redacted(inventory(*rows))[1].names
    assert len(set(names.values())) == len(names)


@pytest.mark.parametrize(
    "written", ["514/UDP", "8000-8010/tcp", "(8080/tcp)", "443->443/tcp", "port 8443", "8080:80",
                "24400/tcp_udp"]
)  # fmt: skip
def test_every_port_form_is_removed(written):
    assert not any(c.isdigit() for c in redact.cleaner(redact.Rules())(written))


@pytest.mark.parametrize(
    ("overrides", "refused"),
    [("overview: [nothing]\n", False), ("hide: [nothing]\n", True)],
)
def test_a_stale_source_only_stops_the_share_over_hide(tmp_path, overrides, refused):
    docs, out = checkout(tmp_path, overrides)
    saved = store.load(docs / "generated/inventory.json")
    saved["sources"]["proxmox"] = {"status": "stale", "read": "T0", "error": "OSError"}
    store.save(docs / "generated/inventory.json", saved)
    assert bool(write.share(docs, out)) is refused


def test_a_control_character_does_not_break_the_drawing(tmp_path):
    link_ = 'links: [{from: apps, to: edge, kind: sync, label: "a\\x01b"}]\n'
    docs, out = checkout(tmp_path, link_)
    assert write.share(docs, out) == []
    ElementTree.fromstring((out / "share.svg").read_text(encoding="utf-8"))


@pytest.mark.parametrize("machine", ["example", "example.test", "test"])
def test_hiding_a_machine_never_breaks_up_a_public_hostname(machine):
    rules = redact.Rules(
        machine_names=True,
        names={"photos.example.test": "photos"},
        domains={"example.test"},
        machines={machine: "client-1"},
    )
    assert redact.cleaner(rules)("see photos.example.test.") == "see photos."


@pytest.mark.parametrize(
    "written", ["VPS.example.test:443", "to:vps.example.test", "vps.example.test."]
)
def test_a_dotted_machine_name_is_hidden_beside_punctuation(written):
    rules = redact.Rules(
        machine_names=True,
        domains={"example.test"},
        machines={"vps.example.test": "client-1"},
    )
    assert "vps" not in redact.cleaner(rules)(written).casefold()


def test_a_machine_named_like_hex_does_not_hide_a_mac_from_removal():
    rules = redact.Rules(machine_names=True, machines={"dc": "guest-1"})
    assert redact.cleaner(rules)("aa:bb:cc:dd:ee:dc") == "[mac]"


def test_ordinary_words_and_times_survive_the_port_rules():
    clean = redact.cleaner(redact.Rules())
    assert clean("Port 8 uplink") == "Port 8 uplink"
    assert clean("nightly at 02:30").startswith("nightly at 02")


@pytest.mark.parametrize("written", ["*.vps.example.test", ".vps.example.test"])
def test_a_dotted_machine_name_is_hidden_behind_a_wildcard(written):
    rules = redact.Rules(
        machine_names=True,
        domains={"example.test"},
        machines={"vps.example.test": "client-1"},
    )
    assert "vps" not in redact.cleaner(rules)(written)


def test_share_cleans_the_access_and_network_views(tmp_path):
    docs, out = checkout(tmp_path, "auth_middlewares: [auth@file]\n")
    assert write.share(docs, out, hide=["machine-names"]) == []
    page = (out / "share.html").read_text(encoding="utf-8")
    assert 'data-pane="access"' in page and 'data-pane="networks"' in page
    for value in PUBLIC + ADDRESSES + ("pve1",):
        assert value not in said(out)


@pytest.mark.parametrize("keep", [(), ("addresses",)])
def test_a_port_forward_rule_name_never_reaches_a_share(tmp_path, keep):
    docs, out = checkout(tmp_path)
    rows = [
        r.Route("unifi", "port-forward", rule, [f"10.0.0.20:{port}"],
                entry=f"home-wan:{port}/tcp_udp")
        for rule, port in (("pve1SSH", "24400"), ("24401", "24401"))
    ]  # fmt: skip
    store.save(docs / "generated/inventory.json", inventory(*rows))
    assert write.share(docs, out, keep=keep, hide=["machine-names"]) == []
    text = said(out)
    assert "pve1ssh" not in text.casefold()
    assert "Port forward 1" in text
    assert ("24401/tcp_udp" in text) is bool(keep)
    if not keep:
        assert "24400" not in text and "24401" not in text


@pytest.mark.parametrize("broken", [False, True])
def test_a_container_host_with_no_record_is_a_machine_name_too(tmp_path, monkeypatch, broken):
    docs, out = checkout(tmp_path)
    inv = inventory(
        container("Secretbox", "thing", ports=["81->80/tcp"]),
        r.Route("traefik", "ingress", "thing.example.test", ["http://10.0.0.77:81"],
                via="traefik", entry="https"),
        r.Route("cloudflare", "tunnel", "other.example.test", ["http://thing:80"], via="x"),
        r.Route("traefik", "ingress", "thing2.example.test", ["http://thing:80"],
                via="traefik", entry="https"),
    )  # fmt: skip
    store.save(docs / "generated/inventory.json", inv)
    if broken:
        monkeypatch.setattr(redact, "apply", lambda model, rules: model)
        assert any("secretbox" in p for p in write.share(docs, out, hide=["machine-names"]))
        assert not out.exists()
    else:
        assert write.share(docs, out, hide=["machine-names"]) == []
        assert "secretbox" not in said(out).casefold()


def test_capitalised_machine_names_are_still_hidden(tmp_path):
    docs, out = checkout(tmp_path)
    assert write.share(docs, out) == []
    assert "Pve1" in said(out)
    assert write.share(docs, out, hide=["machine-names"]) == []
    assert "pve1" not in said(out).casefold()


def test_data_only_the_every_app_tab_holds_is_checked_too(tmp_path, monkeypatch):
    docs, out = checkout(tmp_path)
    build, clean = write.every_tab.every, redact.apply

    def every(*args, **kwargs):
        model = build(*args, **kwargs)
        model.planted = True
        return model

    def apply(m, rules):
        clean(m, rules)
        if getattr(m, "planted", False):  # as if redaction had missed a popup
            next(iter(m.walk())).details.append(("Web address", "10.0.0.20"))

    monkeypatch.setattr(write.every_tab, "every", every)
    monkeypatch.setattr(redact, "apply", apply)
    assert write.share(docs, out)
    assert not out.exists()


def test_the_counts_copy_counts_apps_with_no_sign_in_recorded(tmp_path):
    from homelab_inventory import build

    # Any `own_login:` entry makes the summary list the open apps as "No sign-in recorded".
    docs, _ = checkout(tmp_path, "own_login: [nothing]\n")
    inv = inventory(
        container("apps", "secretapp"),
        r.Route("traefik", "ingress", "secret.example.test", ["http://secretapp:80"],
                via="traefik", entry="https"),
    )  # fmt: skip
    store.save(docs / "generated/inventory.json", inv)
    errors, _ = build.render(docs)
    assert errors == []
    share = docs / "generated/share"
    assert "secretapp" in (share / "share.html").read_text(encoding="utf-8")
    counted = (share / "share-counts.html").read_text(encoding="utf-8")
    assert "sign-in recorded" not in counted.casefold()
    assert "secretapp" not in counted.casefold()


def test_a_storage_with_no_machine_is_renamed_like_a_machine(tmp_path):
    from homelab_inventory import build

    docs, out = checkout(tmp_path)
    inv = inventory(
        r.Storage("proxmox", "Cellarbox", "cifs", server="cellar.example.test"),
        r.Job("proxmox", "weekly", storage="Cellarbox", schedule="sun 02:00", guests=[100]),
    )
    store.save(docs / "generated/inventory.json", inv)
    errors, _ = build.render(docs)
    assert errors == []
    share = docs / "generated/share"
    # Kept where machine names are kept, gone where they are hidden.
    assert "Cellarbox" in (share / "share.html").read_text(encoding="utf-8")
    counted = (share / "share-counts.html").read_text(encoding="utf-8")
    assert "cellarbox" not in counted.casefold()
    assert re.search(r"server [A-Z]\b", counted)
    assert write.share(docs, out, hide=["machine-names"]) == []
    assert "cellarbox" not in said(out).casefold()
    graph = link(inv["records"], empty_overrides())
    rules = redact.rules(inv, graph, hide=["machine-names"])
    assert redact.leaks({"page": "on Cellarbox"}, inv, rules) == ["page: cellarbox"]


@pytest.mark.parametrize(
    "names",
    ["local", "storage", "data", "backup", "store", "machines",
     # Names that are, or are inside, an alias.
     "docker", "guest", "node", "node1", "guest1", "docker1", "storage1", "backups storage1"],
)  # fmt: skip
def test_an_ordinary_storage_name_does_not_stop_the_share(tmp_path, names):
    from homelab_inventory import build

    docs, out = checkout(tmp_path)
    rows = [
        row
        for number, name in enumerate(names.split())
        for row in (
            r.Storage("proxmox", name, "cifs", server="cellar.example.test"),
            r.Job("proxmox", f"job{number}", storage=name, schedule="sun 02:00", guests=[100]),
        )
    ]
    store.save(docs / "generated/inventory.json", inventory(*rows))
    errors, _ = build.render(docs)
    assert errors == []
    assert write.share(docs, out, hide=["machine-names"]) == []


@pytest.mark.parametrize("name", ["node1", "guest1", "docker1", "storage1"])
def test_a_container_named_like_an_alias_does_not_stop_the_share(tmp_path, name):
    from homelab_inventory import build

    docs, out = checkout(tmp_path)
    inv = inventory(
        container("apps", name),
        r.Storage("proxmox", "Cellarbox", "cifs", server="cellar.example.test"),
        r.Job("proxmox", "weekly", storage="Cellarbox", schedule="sun 02:00", guests=[100]),
    )
    store.save(docs / "generated/inventory.json", inv)
    errors, _ = build.render(docs)
    assert errors == []
    assert write.share(docs, out, hide=["machine-names"]) == []


@pytest.mark.parametrize("kind", ["docker", "guest", "storage"])
@pytest.mark.parametrize("keep", [(), ("addresses", "public-names")])
def test_no_part_of_a_hidden_machine_name_survives(tmp_path, kind, keep):
    docs, out = checkout(tmp_path)
    rows = awkward(kind) if kind != "storage" else [
        row for n, name in enumerate(AWKWARD)
        for row in (r.Storage("proxmox", name, "nfs", server="cellar.example.test"),
                    r.Job("proxmox", f"job{n}", storage=name, schedule="sun 02:15", guests=[100]))
    ]  # fmt: skip
    store.save(docs / "generated/inventory.json", inventory(*rows))
    assert write.share(docs, out, keep=keep, hide=["machine-names"]) == []
    text = said(out).casefold()
    for part in ("cedar", "rack", "birch", "elm", "53:44", "db8", "10.0.0.7", "[mac]", "[name]"):
        assert not re.search(rf"(?<![a-z0-9]){re.escape(part)}", text), part


@pytest.mark.parametrize("name, part", [("cedar:2375", "cedar"), ("Rack port 12", "rack"),
                                        ("birch 10.0.0.78", "birch"),
                                        ("elm.example.test:2375", "elm.example.test")])  # fmt: skip
def test_the_leak_check_finds_a_part_of_a_hidden_name(name, part):
    """As when the cleaner took the port off before the name was looked up."""
    inv = inventory(container(name, "thing"))
    rules = redact.rules(inv, link(inv["records"], empty_overrides()), hide=["machine-names"])
    assert f"page: {part}" in redact.leaks({"page": f"on {part.capitalize()} now"}, inv, rules)


def test_a_part_that_survives_stops_the_share(tmp_path, monkeypatch):
    docs, out = checkout(tmp_path)
    store.save(docs / "generated/inventory.json", inventory(*awkward("guest")))
    monkeypatch.setattr(redact, "renamer", lambda rules: str)
    problems = write.share(docs, out, hide=["machine-names"])
    assert "share.html: cedar" in problems and "share.html: rack" in problems
    assert not out.exists()


def test_the_part_of_a_name_that_is_an_alias_is_not_given_to_another(tmp_path):
    docs, out = checkout(tmp_path)
    rows = [r.Guest("proxmox", "guest1:2375", "vm", vmid=150, node="pve1")]
    store.save(docs / "generated/inventory.json", inventory(*rows))
    assert write.share(docs, out, hide=["machine-names"]) == []


def test_a_hidden_name_is_not_replaced_inside_a_longer_address():
    rules = redact.Rules(machine_names=True, machines={"db8::44": "node1", "8080:80": "node2"})
    clean = redact.cleaner(rules)
    assert clean("at 2001:db8::44 now") == "at [address] now"
    assert clean("on db8::44, 8080:80") == "on node1, node2"
