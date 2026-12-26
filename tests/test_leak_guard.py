# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""No real address, MAC or domain may be committed: see leak_guard.py for the rules.

Planted values are built from pieces, so that this file passes the guard itself.
"""

import shutil
import subprocess

import leak_guard
import pytest

PUBLIC_V4 = ".".join(("93", "184", "216", "34"))
PUBLIC_V6 = ":".join(("2606", "4700", "", "1111"))
REAL_MAC = ":".join(("3c", "22", "fb", "12", "34", "56"))
DOTTED_MAC = ".".join(("3c22", "fb12", "3456"))
EUI64 = "fe80::" + ":".join(("3e22", "fbff", "fe12", "3456"))
DOMAIN = ".".join(("nas", "somewhere", "co", "uk"))
URL = "https://" + ".".join(("host", "somewhere", "gmbh"))
EMAIL = "someone@" + ".".join(("somewhere", "pizza"))
BASE = ".".join(("somewhere", "com"))
BARE_MAC = REAL_MAC.replace(":", "")
# PUBLIC_V4 as an IPv4-mapped address written in hex.
MAPPED = "::" + ":".join(("ffff", "5db8", "d822"))
MAPPED_LONG = "0:0:0:0:0:" + MAPPED[2:]
ENDINGS = ("house", "family", "systems", "services", "ninja", "pro", "it", "be", "pl", "dk", "fi")

PLANTED = {
    "ipv4": PUBLIC_V4,
    "ipv6": PUBLIC_V6,
    "ipv6-prefixed": "ipv6:" + PUBLIC_V6,
    "mac": REAL_MAC,
    "mac-dashes": REAL_MAC.upper().replace(":", "-"),
    "mac-dotted": DOTTED_MAC,
    "mac-in-link-local": EUI64,
    "domain": DOMAIN,
    "url": URL,
    "email": EMAIL,
    "wildcard": "*." + BASE,
    "leading-dot": "." + BASE,
    "after-a-variable": "${SUB}." + BASE,
    "dash-after": BASE + "-cert",
    "underscore-after": BASE + "_x",
    "url-underscore-after": URL + "_x",
    "mac-bare": BARE_MAC,
    "mac-bare-upper": "id=" + BARE_MAC.upper(),
    "mac-bare-after-a-dash": "host-" + BARE_MAC,
    "mapped": MAPPED,
    "mapped-long": MAPPED_LONG,
    "mapped-prefixed": "ipv6:" + MAPPED,
    **{"ending-" + e: ".".join(("nas", "somewhere", e)) for e in ENDINGS},
}
FILES = (
    "uv.lock",
    "node/package-lock.json",
    "docs/picture.svg",
    "docs/page.html",
    "src/page.js",
    "src/module.py",
    "README.md",
    ".env.example",
    "Dockerfile",
    ".github/workflows/ci.yml",
)


def plant(root, name, text):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))


def found(root):
    return {(f.file, f.line) for f in leak_guard.scan(root)}


@pytest.mark.parametrize("kind", PLANTED)
def test_a_planted_value_is_found(tmp_path, kind):
    plant(tmp_path, "notes.txt", f"first line\nsee {PLANTED[kind]} here\n")
    assert found(tmp_path) == {("notes.txt", 2)}


@pytest.mark.parametrize("name", FILES)
def test_no_file_type_is_skipped(tmp_path, name):
    plant(tmp_path, name, f'"{PUBLIC_V4}"\n')
    assert found(tmp_path) == {(name, 1)}


def test_a_file_name_is_checked(tmp_path):
    plant(tmp_path, f"{DOMAIN}.txt", "nothing\n")
    assert found(tmp_path) == {(f"{DOMAIN}.txt", 0)}


@pytest.mark.parametrize(
    "data",
    [b"\x89PNG\r\n\x1a\n\xff\xfe", PUBLIC_V4.encode("utf-16"), PUBLIC_V4.encode("utf-16-le")],
)
def test_a_file_that_cannot_be_read_as_text_fails(tmp_path, data):
    plant(tmp_path, "picture.png", data)
    assert found(tmp_path) == {("picture.png", 0)}


def test_values_for_examples_pass(tmp_path):
    plant(
        tmp_path,
        "notes.txt",
        "192.0.2.7 198.51.100.7 203.0.113.7 2001:db8::7 00:00:5E:00:53:2a 10.0.0.1\n"
        "192.168.1.1 172.16.0.1 100.64.0.1 127.0.0.1 0.0.0.0 255.255.255.0 224.0.0.251\n"
        "fe80::1 ::1 12:34:56 a.example.com b.example.net c.example.org d.test e.example\n"
        "https://github.com/modem7 x.py y.sh v1.2.3 image:tag@sha256:0\n"
        "*.example.com .example.net ${SUB}.example.org example.com-cert example.test_x\n"
        "00005e00532a 202601150300 0123456789abcdef0123456789abcdef01234567\n"
        "550e8400-e29b-41d4-a716-a1b2c3d4e5f6 ::ffff:c000:207 2001:db8::ffff:5db8:d822\n",
    )
    assert found(tmp_path) == set()


def test_the_finding_does_not_repeat_the_value(tmp_path):
    plant(tmp_path, "notes.txt", f"{PUBLIC_V4} {DOMAIN}\n")
    findings = leak_guard.scan(tmp_path)
    said = f"{findings} {leak_guard.report(findings)}"
    assert "notes.txt:1" in said
    assert PUBLIC_V4 not in said and DOMAIN not in said


@pytest.mark.parametrize("name", ["uv.lock", "node/package-lock.json"])
def test_a_registry_host_is_allowed_only_in_a_lockfile(tmp_path, name):
    registry = "https://" + ".".join(("registry", "npmjs", "org")) + "/a.tgz\n"
    plant(tmp_path, name, registry)
    assert found(tmp_path) == set()
    plant(tmp_path, "src/module.py", registry)
    assert found(tmp_path) == {("src/module.py", 1)}


def test_an_exception_holds_only_in_its_own_file(tmp_path):
    value, names = next(iter(leak_guard.EXCEPTIONS.items()))
    plant(tmp_path, sorted(names)[0], value + "\n")
    assert found(tmp_path) == set()
    plant(tmp_path, "elsewhere.txt", value + "\n")
    assert found(tmp_path) == {("elsewhere.txt", 1)}


def test_without_git_ignored_folders_are_left_out(tmp_path):
    plant(tmp_path, "kept/file.txt", "nothing\n")
    for folder in (".venv", "node/node_modules", "src/__pycache__", ".pytest_cache"):
        plant(tmp_path, f"{folder}/file.txt", PUBLIC_V4)
    assert leak_guard.tracked(tmp_path) == ["kept/file.txt"]


def test_with_git_only_tracked_files_are_listed(tmp_path):
    git = shutil.which("git")
    assert git, "git is needed for this test"
    plant(tmp_path, "tracked.txt", "nothing\n")
    plant(tmp_path, "untracked.txt", "nothing\n")
    subprocess.run([git, "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run([git, "add", "tracked.txt"], cwd=tmp_path, check=True)
    assert leak_guard.tracked(tmp_path) == ["tracked.txt"]


def test_a_broken_git_folder_fails(tmp_path):
    plant(tmp_path, ".git", "gitdir: nowhere\n")
    plant(tmp_path, "file.txt", "nothing\n")
    with pytest.raises((OSError, subprocess.CalledProcessError)):
        leak_guard.scan(tmp_path)


def test_scanning_nothing_fails(tmp_path):
    with pytest.raises(RuntimeError):
        leak_guard.scan(tmp_path)


def test_the_repo_is_scanned():
    names = set(leak_guard.tracked(leak_guard.ROOT))
    assert names >= {
        "pyproject.toml",
        "uv.lock",
        "node/package-lock.json",
        "node/render.js",
        "docs/how-images-are-made.svg",
        "docs/how-images-are-made.html",
        "tests/leak_guard.py",
        "tests/test_leak_guard.py",
        ".github/ISSUE_TEMPLATE/config.yml",
    }


def test_the_repo_holds_only_values_for_examples():
    assert leak_guard.report(leak_guard.scan(leak_guard.ROOT)) == []


def test_every_exception_is_still_needed():
    assert leak_guard.stale(leak_guard.ROOT, leak_guard.EXCEPTIONS) == []


@pytest.mark.parametrize(
    "value, text",
    [
        (".".join(("1", "2", "3", "4")), ".".join(("11", "2", "3", "4"))),
        (BASE, "nas." + BASE),
    ],
)
def test_an_exception_inside_a_longer_value_is_stale(tmp_path, value, text):
    plant(tmp_path, "file.txt", text + "\n")
    assert leak_guard.stale(tmp_path, {value: {"file.txt"}}) == [(value, "file.txt")]
    plant(tmp_path, "file.txt", value + "\n")
    assert leak_guard.stale(tmp_path, {value: {"file.txt"}}) == []
