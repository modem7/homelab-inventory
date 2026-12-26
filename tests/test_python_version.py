# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""A fresh checkout must run on the Python that CI, the Pages build and the image use."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def test_the_pinned_python_is_the_one_that_is_tested():
    pinned = read(".python-version").strip()
    for name in (".github/workflows/ci.yml", ".github/workflows/pages.yml"):
        assert re.findall(r'python-version: "([\d.]+)"', read(name)) == [pinned], name
    assert f"uv:python{pinned}-" in read("Dockerfile")


def test_renovate_does_not_move_the_pin_on_its_own():
    rules = json.loads(read("renovate.json"))["packageRules"]
    assert any(r.get("matchManagers") == ["pyenv"] and r.get("enabled") is False for r in rules)
