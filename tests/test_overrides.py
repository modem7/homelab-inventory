# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
import pytest

from homelab_inventory import overrides


def write(tmp_path, text):
    path = tmp_path / "overrides.yml"
    path.write_text(text, encoding="utf-8")
    return path


def test_missing_file_gives_empty_overrides(tmp_path):
    data, warnings = overrides.load(tmp_path / "overrides.yml")
    assert data == {"hosts": [], "links": [], "overview": [], "hide": [],
                    "ignore": [], "auth_middlewares": [], "traefik_host": "",
                    "purposes": {}, "own_login": [],
                    "public": [], "groups": [], "backup_places": []}
    assert warnings == []


@pytest.mark.parametrize(
    "text",
    [
        "- a list",
        "linkz: []",
        "links: nope",
        "links: [{from: a, to: b}]",
        "hosts: [{role: x}]",
        "hosts: [{name: 5}]",
        "hide: [5]",
        "hosts: [{name: nas, addresses: '10.0.0.9'}]",
        "hosts: [{name: nas, macs: [1]}]",
        "links: [{from: a, to: b, kind: x, label: 1}]",
    ],
)
def test_badly_shaped_file_raises(tmp_path, text):
    with pytest.raises(overrides.OverrideError):
        overrides.load(write(tmp_path, text))


@pytest.mark.parametrize(
    "value", ["attic", "{a: b}", "[1]", "['']", "[' ']", "[[attic]]", "[null]"]
)
def test_backup_places_must_be_a_list_of_names(tmp_path, value):
    path = tmp_path / "overrides.yml"
    path.write_text(f"backup_places: {value}\n", encoding="utf-8")
    with pytest.raises(overrides.OverrideError, match="backup_places"):
        overrides.load(path)


def test_public_addresses_never_leave_the_loader(tmp_path):
    path = write(tmp_path, "links: [{from: a, to: b, kind: x, label: 'via 9.9.9.9'}]")
    data, warnings = overrides.load(path)
    assert data["links"][0]["label"] == "via public-unnamed"
    assert len(warnings) == 1


def test_a_file_that_is_not_utf8_is_reported_not_raised(tmp_path):
    path = tmp_path / "overrides.yml"
    path.write_bytes("hide: [café]".encode("cp1252"))
    with pytest.raises(overrides.OverrideError, match="not UTF-8"):
        overrides.load(path)
