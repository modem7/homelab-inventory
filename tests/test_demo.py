import ipaddress
import os
import re
import socket
import subprocess
import sys

import pytest

from homelab_inventory import cli

PAGES = ("README", "proxmox", "docker-hosts", "network", "ingress", "unmatched")
TABS = ("summary", "access", "networks", "overview", "every")
RESERVED = [
    ipaddress.ip_network(n)
    for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "2001:db8::/32")
]
IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.]*\d)")
IPV6 = re.compile(r"(?<![\w:])(?:[0-9A-Fa-f]{0,4}:){2,7}[0-9A-Fa-f]{0,4}(?![\w:])")
MAC = re.compile(r"(?<![0-9A-Za-z])(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}(?![0-9A-Za-z])")
# Endings that make a dotted word a domain; file names and script properties are not.
DOMAIN = re.compile(
    r"(?<![\w.-])(?:[\w-]+\.)+(?:com|net|org|io|uk|dev|app|me|co|de|us|info|xyz|cloud|tv|"
    r"test|example|home|lan|local|internal|arpa)(?![\w-])",
    re.IGNORECASE,
)
# The pages' own link to this tool, and the SVG namespace.
NOT_DATA = ("github.com", "www.w3.org")


def demo(monkeypatch, out) -> int:
    monkeypatch.setattr(sys, "argv", ["homelab-inventory", "demo", "--out", str(out)])
    with pytest.raises(SystemExit) as stop:
        cli.main()
    return stop.value.code


def files(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes()
            for p in folder.rglob("*") if p.is_file()}  # fmt: skip


def test_demo_renders_every_page(tmp_path, monkeypatch, capsys):
    def blocked(*args, **kwargs):
        raise AssertionError("the demo used the network")

    for name in ("socket", "create_connection", "getaddrinfo"):
        monkeypatch.setattr(socket, name, blocked)
    for name in list(os.environ):
        if name.endswith("_TOKEN") or name.startswith("UDMP_"):
            monkeypatch.delenv(name)
    # A folder that looks like a real homelab: none of it may be read or changed.
    here = tmp_path / "here"
    (here / "inventory").mkdir(parents=True)
    (here / "inventory/config.yml").write_text("not: [valid", encoding="utf-8")
    (here / "inventory/overrides.yml").write_text("not: [valid")
    before = files(here)
    monkeypatch.chdir(here)
    out = tmp_path / "out"
    out.mkdir()

    assert demo(monkeypatch, out) == 0

    assert files(here) == before
    generated = out / "generated"
    for page in PAGES:
        assert (generated / f"{page}.md").stat().st_size > 200, page
    for name in ("diagram.svg", "share/share.html", "share/share-counts.html"):
        assert (generated / name).stat().st_size > 1000, name
    text = (generated / "diagram.html").read_text(encoding="utf-8")
    assert "1 has no sign-in recorded" in text
    panes = re.split(r'data-pane="(\w+)"', text)
    found = dict(zip(panes[1::2], panes[2::2], strict=True))
    for tab in TABS:
        assert found[tab].count('data-id="') >= 3, tab
    unmatched = (generated / "unmatched.md").read_text(encoding="utf-8")
    assert "Every source and host was read." in unmatched
    assert "No errors in overrides.yml." in unmatched
    assert "No ambiguous matches." in unmatched
    said = capsys.readouterr()
    assert str(out) in said.out
    for line in said.err.splitlines():
        assert "pictures not written" in line, line  # only Chromium may be missing


def test_demo_data_is_reserved(tmp_path, monkeypatch):
    out = tmp_path / "out"
    assert demo(monkeypatch, out) == 0
    seen = {"ip": set(), "mac": set(), "domain": set()}
    for name, data in files(out).items():
        if name.endswith(".png"):
            continue
        text = re.sub(r"url\(data:font/[^)]*\)", "", data.decode("utf-8"))
        for found in IPV4.findall(text) + IPV6.findall(text):
            try:
                address = ipaddress.ip_address(found)
            except ValueError:
                continue
            if found != "::":
                assert any(address in network for network in RESERVED), f"{name}: {found}"
                seen["ip"].add(found)
        for found in MAC.findall(text):
            assert found.lower().replace("-", ":").startswith("00:00:5e:00:53:"), name
            seen["mac"].add(found)
        for found in DOMAIN.findall(text):
            found = found.lower()
            if found in NOT_DATA:
                continue
            last_two = ".".join(found.split(".")[-2:])
            assert (
                last_two in ("example.com", "example.net", "example.org")
                or found.endswith((".test", ".example"))
            ), f"{name}: {found}"
            seen["domain"].add(found)
    assert all(seen.values()), seen  # the patterns did find the invented data


def test_demo_without_node_writes_the_pages_and_says_so(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOMELAB_INVENTORY_NODE", str(tmp_path / "nowhere"))
    out = tmp_path / "out"
    assert demo(monkeypatch, out) == 0
    for page in PAGES:
        assert (out / f"generated/{page}.md").exists()
    assert not (out / "generated/diagram.html").exists()
    said = capsys.readouterr()
    assert "diagrams and share copies skipped" in said.out
    assert said.err == ""


@pytest.mark.parametrize(
    "name", ["notes.txt", "inventory/config.yml", ".homelab-inventory-demo"]
)
def test_demo_refuses_a_folder_it_did_not_make(tmp_path, monkeypatch, capsys, name):
    out = tmp_path / "out"
    (out / name).parent.mkdir(parents=True)
    (out / name).write_text("mine")
    before = files(out)
    assert demo(monkeypatch, out) == 1
    assert files(out) == before
    assert "not written" in capsys.readouterr().err


def test_demo_refuses_a_file(tmp_path, monkeypatch):
    out = tmp_path / "out"
    out.write_text("mine")
    assert demo(monkeypatch, out) == 1
    assert out.read_text() == "mine"


@pytest.mark.parametrize(
    "name", ["inventory/config.yml", "inventory/overrides.yml", "generated/inventory.json"]
)
def test_demo_runs_again_but_not_over_changed_data(tmp_path, monkeypatch, name):
    out = tmp_path / "out"
    assert demo(monkeypatch, out) == 0
    assert demo(monkeypatch, out) == 0
    (out / name).write_text((out / name).read_text() + "\n")
    before = files(out)
    assert demo(monkeypatch, out) == 1
    assert files(out) == before


def test_demo_never_loads_the_collectors(tmp_path):
    # udmp reads a .env as soon as it is imported, so the demo must not import it.
    code = (
        "import sys\n"
        "from homelab_inventory import cli\n"
        "sys.argv = ['homelab-inventory', 'demo', '--out', sys.argv[1]]\n"
        "try:\n"
        "    cli.main()\n"
        "except SystemExit as stop:\n"
        "    assert stop.code == 0, stop.code\n"
        "assert 'udmp' not in sys.modules\n"
    )
    subprocess.run([sys.executable, "-c", code, str(tmp_path / "out")], check=True)
