# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Hand-written facts from inventory/overrides.yml, checked and sanitised."""

import re
from pathlib import Path

import yaml

from .sanitise import sanitise

KEYS = {"hosts": list, "links": list, "overview": list, "hide": list,
        "ignore": list, "auth_middlewares": list, "traefik_host": str,
        "purposes": dict, "own_login": list,
        "public": list, "groups": list, "backup_places": list}
REQUIRED = {"hosts": ("name",), "links": ("from", "to", "kind")}


class OverrideError(Exception):
    pass


def _check_group(row) -> None:
    name = row.get("name") if isinstance(row, dict) else None
    if not isinstance(name, str) or not name.strip():
        raise OverrideError("overrides.yml: every groups entry needs a name")
    about = f"overrides.yml: group {name!r}"
    for key in row:
        if key not in ("name", "colour", "words"):
            raise OverrideError(f"{about}: unknown key {key!r}")
    words = row.get("words")
    # A word with no letter or digit would match every app.
    if not isinstance(words, list) or not words or not all(
        isinstance(w, str) and any(c.isalnum() for c in w) for w in words
    ):
        raise OverrideError(f"{about} needs words: a list of text")
    colour = row.get("colour", "#000000")
    if not isinstance(colour, str) or not re.fullmatch("#[0-9a-fA-F]{6}", colour):
        raise OverrideError(f'{about}: colour must be "#rrggbb", in quotes')


def empty() -> dict:
    return {key: kind() for key, kind in KEYS.items()}


def load(path: Path, public_names=None, private=()) -> tuple[dict, list[str]]:
    """Return the overrides and any warnings. A badly shaped file raises."""
    try:
        text = path.read_text(encoding="utf-8") if path.exists() else ""
    except UnicodeDecodeError:
        raise OverrideError("overrides.yml is not UTF-8: save it as UTF-8") from None
    data = yaml.safe_load(text) or {}
    if not isinstance(data, dict):
        raise OverrideError("overrides.yml must be a mapping")
    out = empty()
    for key, value in data.items():
        if key not in KEYS:
            raise OverrideError(f"overrides.yml: unknown key {key!r}")
        if value is None:
            continue
        if not isinstance(value, KEYS[key]):
            raise OverrideError(f"overrides.yml: {key} must be a {KEYS[key].__name__}")
        out[key] = value
    for key, fields in REQUIRED.items():
        for row in out[key]:
            if not isinstance(row, dict) or any(
                not isinstance(row.get(f), str) or not row[f] for f in fields
            ):
                raise OverrideError(f"overrides.yml: every {key} entry needs {', '.join(fields)}")
    for row in out["hosts"]:
        lists = [row.get(f, []) for f in ("addresses", "macs", "aliases")]
        texts = [isinstance(v, list) and all(isinstance(i, str) for i in v) for v in lists]
        if not all(texts) or not isinstance(row.get("role", ""), str):
            raise OverrideError("overrides.yml: host addresses, macs and aliases are lists of text")
    if any(not isinstance(row.get("label", ""), str) for row in out["links"]):
        raise OverrideError("overrides.yml: a link label must be text")
    for key in ("overview", "hide", "ignore", "auth_middlewares", "own_login",
                "public"):
        if any(not isinstance(v, str) for v in out[key]):
            raise OverrideError(f"overrides.yml: {key} entries must be names")
    if any(not isinstance(v, str) or not v.strip() for v in out["backup_places"]):
        raise OverrideError("overrides.yml: backup_places entries must be names")
    if any(not isinstance(t, str) or not t for pair in out["purposes"].items() for t in pair):
        raise OverrideError("overrides.yml: purposes maps an app name to a group name")
    for row in out["groups"]:
        _check_group(row)
    clean, unnamed = sanitise(out, public_names or {}, private)
    warnings = []
    if unnamed:
        warnings.append(f"overrides.yml: {unnamed} public address(es) replaced; use a role name")
    return clean, warnings
