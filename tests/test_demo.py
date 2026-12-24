import ast
import io
import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
import tokenize
from pathlib import Path

import pytest

from homelab_inventory import cli
from homelab_inventory import demo as demo_data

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
# Any dotted word with a lettered ending, for text we wrote ourselves.
ANY_DOMAIN = re.compile(r"(?<![\w.-])(?:[\w-]+\.)+[A-Za-z]{2,}(?![\w-])")
FILE_NAMES = ("config.yml", "overrides.yml", "inventory.json", "config.example.yml")


def reserved_domain(name: str) -> bool:
    last_two = ".".join(name.split(".")[-2:])
    return last_two in ("example.com", "example.net", "example.org") or name.endswith(
        (".test", ".example")
    )


def unreserved(text: str, written: str) -> list[str]:
    """Addresses and MACs in `text`, and domains in `written`, that are not for examples."""
    bad = []
    for found in IPV4.findall(text) + IPV6.findall(text):
        try:
            address = ipaddress.ip_address(found)
        except ValueError:
            continue
        if found != "::" and not any(address in network for network in RESERVED):
            bad.append(found)
    bad += [m for m in MAC.findall(text)
            if not m.lower().replace("-", ":").startswith("00:00:5e:00:53:")]  # fmt: skip
    bad += [d for d in ANY_DOMAIN.findall(written)
            if d.lower() not in FILE_NAMES and not reserved_domain(d.lower())]  # fmt: skip
    return bad


def written_in(source: str) -> str:
    """The comments and strings of some Python: where a domain could be written."""
    said = [n.value for n in ast.walk(ast.parse(source))
            if isinstance(n, ast.Constant) and isinstance(n.value, str)]  # fmt: skip
    said += [t.string for t in tokenize.generate_tokens(io.StringIO(source).readline)
             if t.type == tokenize.COMMENT]  # fmt: skip
    return "\n".join(said)


@pytest.mark.parametrize("planted", ["8.8.8.8", "10.1.2.3", "nas.acme.biz", "00:11:22:33:44:55"])
def test_a_planted_value_in_a_comment_is_found(planted):
    source = f"x = 1  # see {planted}\n"
    assert unreserved(source, written_in(source)) == [planted]


def test_demo_source_and_records_are_reserved():
    source = Path(demo_data.__file__).read_text(encoding="utf-8")
    assert unreserved(source, written_in(source)) == []
    # Before `sanitise`, which would hide a public address from the output.
    records = json.dumps(demo_data.records())
    assert unreserved(records, records) == []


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
    (here / "inventory/overrides.yml").write_text("not: [valid", encoding="utf-8")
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
    # A storage with no machine behind it is not named in the counts copy.
    assert "glacier" in (generated / "share/share.html").read_text(encoding="utf-8").lower()
    counted = (generated / "share/share-counts.html").read_text(encoding="utf-8")
    assert "glacier" not in counted.lower()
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
            assert reserved_domain(found), f"{name}: {found}"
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
    (out / name).write_text("mine", encoding="utf-8")
    before = files(out)
    assert demo(monkeypatch, out) == 1
    assert files(out) == before
    assert "not written" in capsys.readouterr().err


def test_demo_refuses_a_file(tmp_path, monkeypatch):
    out = tmp_path / "out"
    out.write_text("mine", encoding="utf-8")
    assert demo(monkeypatch, out) == 1
    assert out.read_text(encoding="utf-8") == "mine"


@pytest.mark.parametrize(
    "name", ["inventory/config.yml", "inventory/overrides.yml", "generated/inventory.json"]
)
def test_demo_runs_again_but_not_over_changed_data(tmp_path, monkeypatch, name):
    out = tmp_path / "out"
    assert demo(monkeypatch, out) == 0
    assert demo(monkeypatch, out) == 0
    (out / name).write_text((out / name).read_text(encoding="utf-8") + "\n", encoding="utf-8")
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


def test_demo_prints_a_folder_that_the_console_cannot_encode(tmp_path):
    out = tmp_path / "demo-\u03a9"
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}
    code = "from homelab_inventory.cli import main; main()"
    done = subprocess.run(
        [sys.executable, "-c", code, "demo", "--out", str(out)], env=env, capture_output=True
    )
    assert done.returncode == 0, done.stderr.decode("cp1252", errors="replace")
    assert b"demo: written" in done.stdout
