# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Text files are UTF-8 whatever the machine's locale says (Windows defaults to cp1252)."""

import ast
import os
import subprocess
import sys
from pathlib import Path

TESTS = Path(__file__).parent
SRC = TESTS.parent / "src/homelab_inventory"


def test_every_text_read_and_write_names_its_encoding():
    missing = []
    for path in sorted([*SRC.rglob("*.py"), *TESTS.glob("*.py")]):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = getattr(func, "attr", getattr(func, "id", ""))
            if name in ("read_text", "write_text", "open") and not any(
                k.arg == "encoding" for k in node.keywords
            ):
                missing.append(f"{path.relative_to(TESTS.parent).as_posix()}:{node.lineno}")
    assert missing == []


def test_demo_render_and_share_work_without_a_utf8_locale(tmp_path):
    # An ASCII locale on Linux, cp1252 on Windows: neither can hold what the pages say.
    env = {**os.environ, "LC_ALL": "C", "PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0"}

    def tool(*args):
        code = "from homelab_inventory.cli import main; main()"
        done = subprocess.run([sys.executable, "-c", code, *args], env=env, capture_output=True)
        assert done.returncode == 0, done.stderr.decode(errors="replace")

    out = tmp_path / "out"
    tool("demo", "--out", str(out))
    # A hand-written file with a letter outside ASCII has to be read as UTF-8 too.
    overrides = out / "inventory/overrides.yml"
    text = overrides.read_text(encoding="utf-8").replace("label: UPS", "label: caf\u00e9")
    overrides.write_text(text, encoding="utf-8")
    tool("render", "--docs", str(out))
    tool("share", "--docs", str(out), "--out", str(tmp_path / "shared"))
    assert "caf\u00e9" in (out / "generated/network.md").read_text(encoding="utf-8")
