# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""The README's pictures and demo link must be files the Pages workflow publishes."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://modem7.github.io/homelab-inventory/"
PUBLISHED = {"index.html", "summary.png", "every.png"}
COPY = re.compile(r'^\s*cp "\$from/([\w./-]+)" "\$site/([\w.-]+)"$', re.MULTILINE)


def jobs() -> dict:
    text = (ROOT / ".github/workflows/pages.yml").read_text(encoding="utf-8")
    return yaml.safe_load(text)["jobs"]


def script() -> str:
    return "\n".join(s.get("run", "") for job in jobs().values() for s in job["steps"])


def linked() -> set[str]:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    paths = re.findall(re.escape(SITE) + r"([\w./-]*)", readme)
    return {path or "index.html" for path in paths}


def test_every_pages_url_in_the_readme_is_published():
    assert linked() == PUBLISHED


def test_only_the_demo_diagram_and_pictures_are_published():
    copies = {target: source for source, target in COPY.findall(script())}
    assert copies == {
        "index.html": "diagram.html",
        "summary.png": "share/share-summary.png",
        "every.png": "share/share-every.png",
    }
    # Nothing else is put in the folder, and that folder is what is uploaded.
    assert script().count("$site") == len(PUBLISHED) + 1  # the three copies and mkdir
    (upload,) = [
        s
        for job in jobs().values()
        for s in job["steps"]
        if s.get("uses", "").startswith("actions/upload-pages-artifact@")
    ]
    assert upload["with"] == {"path": "${{ runner.temp }}/site"}


def test_a_missing_picture_stops_the_workflow():
    # `demo` only warns when a picture is not written, so the script has to look.
    checked = re.search(r"^\s*for file in (.+); do$", script(), re.MULTILINE).group(1)
    assert set(checked.split()) == {source for source, _ in COPY.findall(script())}
    assert 'test -s "$from/$file" ||' in script()


def test_the_jobs_run_only_when_the_repository_is_public():
    for job in jobs().values():
        assert job["if"] == "github.event.repository.visibility == 'public'"


def test_only_master_and_a_manual_run_start_it_and_only_deploy_can_write():
    workflow = yaml.safe_load((ROOT / ".github/workflows/pages.yml").read_text(encoding="utf-8"))
    # YAML 1.1 reads the key `on` as true.
    assert workflow[True] == {"push": {"branches": ["master"]}, "workflow_dispatch": {}}
    assert workflow["permissions"] == {}
    assert {name: job["permissions"] for name, job in workflow["jobs"].items()} == {
        "build": {"contents": "read"},
        "deploy": {"pages": "write", "id-token": "write"},
    }
