# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
import json
import os
import subprocess
import sys

import pytest
from sample import inventory

from homelab_inventory import build, cli, store


def checkout(tmp_path, overrides=""):
    (tmp_path / "inventory").mkdir()
    (tmp_path / "inventory/config.yml").write_text("public_names: {}\n", encoding="utf-8")
    (tmp_path / "inventory/overrides.yml").write_text(overrides, encoding="utf-8")
    store.save(tmp_path / "generated/inventory.json", inventory())
    return tmp_path


def read_all(docs):
    found = (docs / "generated").iterdir()
    return {p.name: p.read_text(encoding="utf-8") for p in found if p.is_file()}


def test_render_writes_links_and_pages_and_is_stable(tmp_path):
    docs = checkout(tmp_path)
    assert build.render(docs) == ([], [])
    first = read_all(docs)
    assert json.loads(first["inventory.json"])["links"]
    build.render(docs)
    assert read_all(docs) == first


def test_override_problems(tmp_path):
    docs = checkout(tmp_path, "hide: [nothing]\n")
    errors, _ = build.render(docs)
    assert errors == ["hide: nothing is not in the inventory"]
    assert (docs / "generated/README.md").exists()


def test_override_problem_is_only_a_warning_while_a_source_is_down(tmp_path):
    docs = checkout(tmp_path, "hide: [nothing]\n")
    saved = store.load(docs / "generated/inventory.json")
    saved["sources"]["unifi"] = {"status": "stale", "read": "T0", "error": "OSError"}
    store.save(docs / "generated/inventory.json", saved)
    assert build.render(docs) == ([], ["hide: nothing is not in the inventory"])


def test_public_address_in_overrides_reaches_no_output(tmp_path):
    docs = checkout(
        tmp_path,
        "hosts: [{name: cloud, role: 'at 9.9.9.9'}]\n"
        "links: [{from: cloud, to: apps, kind: sync, label: 9.9.9.9}]\n",
    )
    _, warnings = build.render(docs)
    assert warnings
    assert not any("9.9.9.9" in text for text in read_all(docs).values())


def test_render_without_an_inventory_says_so(tmp_path):
    errors, _ = build.render(tmp_path)
    assert "run collect first" in errors[0]


def test_bad_overrides_file_still_rewrites_the_pages(tmp_path):
    docs = checkout(tmp_path, "hide: oops\n")
    errors, _ = build.render(docs)
    assert errors == ["overrides.yml: hide must be a list"]
    assert (docs / "generated/README.md").exists()


def test_pages_do_not_depend_on_hash_order(tmp_path):
    docs = checkout(tmp_path)
    code = "import sys, pathlib; from homelab_inventory import build; "
    code += "build.render(pathlib.Path(sys.argv[1]))"
    seen = []
    for seed in ("1", "2"):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        subprocess.run([sys.executable, "-c", code, str(docs)], env=env, check=True)
        seen.append(read_all(docs))
    assert seen[0] == seen[1]


def test_render_writes_the_diagram_and_links_it(tmp_path):
    docs = checkout(tmp_path)
    assert build.render(docs) == ([], [])
    # The embed depends on whether Chromium took screenshots; the link is always there.
    assert "](diagram.svg)" in (docs / "generated/README.md").read_text(encoding="utf-8")
    assert (docs / "generated/diagram.html").exists()


def test_the_readme_shows_the_screenshots_when_they_exist(tmp_path):
    docs = checkout(tmp_path)
    build.render(docs)
    for name in ("share-summary.png", "share-every.png"):
        (docs / "generated/share").mkdir(parents=True, exist_ok=True)
        (docs / "generated/share" / name).write_bytes(b"png")
    build.render(docs)
    readme = (docs / "generated/README.md").read_text(encoding="utf-8")
    assert "![Summary](share/share-summary.png)" in readme
    assert "![Every app](share/share-every.png)" in readme
    assert "![Homelab diagram]" not in readme
    assert "[diagram.svg](diagram.svg)" in readme


def test_without_node_the_pages_are_still_written(tmp_path, monkeypatch):
    docs = checkout(tmp_path)
    monkeypatch.setenv("HOMELAB_INVENTORY_NODE", str(tmp_path / "nowhere"))
    errors, _ = build.render(docs)
    assert errors[0].startswith("diagram not written")
    assert (docs / "generated/README.md").exists()


@pytest.mark.parametrize("installed", [False, True])
@pytest.mark.parametrize("command", ["render", "share"])
def test_drawing_takes_only_the_node_folder_from_env_file(
        tmp_path, monkeypatch, command, installed):
    # Found up from the install, or in this folder; never a developer's own .env.
    found = tmp_path / ("install/.env" if installed else ".env")
    found.parent.mkdir(exist_ok=True)
    monkeypatch.setattr(cli, "find_dotenv", lambda: str(found) if installed else "")
    found.write_text(
        "HOMELAB_INVENTORY_NODE=elsewhere\nPROXMOX_TOKEN=made-up\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    for name in ("HOMELAB_INVENTORY_NODE", "PROXMOX_TOKEN"):
        monkeypatch.setenv(name, "")  # so monkeypatch puts it back afterwards
        monkeypatch.delenv(name)
    extra = ["--out", str(tmp_path / "out")] if command == "share" else []
    argv = ["homelab-inventory", command, "--docs", str(tmp_path), *extra]
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit):
        cli.main()
    assert os.environ["HOMELAB_INVENTORY_NODE"] == "elsewhere"
    assert "PROXMOX_TOKEN" not in os.environ
