# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""The rules for what may be committed: only addresses, MACs and domains made for examples.

- MACs: only the documentation block 00:00:5E:00:53:xx. Read with colons, dashes, Cisco
  dots, bare (12 hex digits with at least one letter) and inside a link-local address.
- IP addresses: a public one must be in a documentation range. IPv4-mapped IPv6 is read too.
- Domains: only names made for examples and the services in SERVICES.

A domain is a dotted word with one of the endings in TLDS, or a dotted host after `://` or `@`.
A single-label host, as in `http://name:port`, passes.
Every file is read, lockfiles, SVG and HTML included. A file that is not UTF-8 text fails.
The registry hosts in LOCKFILE_HOSTS are allowed in the two lockfiles and this file only.

Not caught: machine names; endings not in TLDS (README.md names the common ones); an address
written with dashes (93-184-216-34), regex-escaped, split up or encoded; a MAC made only of
digits with no separators, or straight after a group like a UUID's; a MAC inside a ULA
address (EUI-64).
"""

import ipaddress
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

RESERVED = [
    ipaddress.ip_network(n)
    for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "2001:db8::/32")
]
MAC_BLOCK = "00005e0053"

IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.]*\d)")
IPV6 = re.compile(r"(?<![\w:])(?:[0-9A-Fa-f]{0,4}:){2,7}[0-9A-Fa-f]{0,4}(?![\w:])")
MAC = re.compile(r"(?<![0-9A-Za-z])(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}(?![0-9A-Za-z])")
DOTTED_MAC = re.compile(r"(?<![\w.])(?:[0-9A-Fa-f]{4}\.){2}[0-9A-Fa-f]{4}(?![\w.])")
# Exactly 12 hex digits with a letter among them: longer hashes, numbers and the last group
# of a UUID do not match.
BARE_MAC = re.compile(
    r"(?<![0-9A-Za-z])(?<![0-9A-Fa-f]{4}-)(?=[0-9]*[A-Fa-f])[0-9A-Fa-f]{12}(?![0-9A-Za-z])"
)
# Endings that make a dotted word a domain. Left out because file names and code use them:
# at id is sh md py to group network one top host page link name jobs direct health place
# run box click domains.
TLDS = (
    "com|net|org|io|uk|dev|app|me|co|de|us|info|xyz|cloud|tv|test|example|invalid|home|lan|"
    "local|localdomain|internal|arpa|biz|online|site|tech|email|ai|eu|fr|nl|ie|au|ca|nz|ch|"
    "se|no|es|gg|cc|ws|live|club|shop|store|blog|wiki|zone|space|world|life|work|house|"
    "family|systems|services|ninja|pro|it|be|pl|dk|fi|cz|ru|cn|jp|kr|in|br|mx|za|pt|gr|hu|ro|"
    "sk|si|hr|lt|lv|ee|bg|ua|tr|il|ar|cl|pe|ph|my|sg|hk|tw|th|vn|im|so|ly|st|am|fm|ms|ps|pm|"
    "gl|la|li|lu|mc|media|solutions|technology|digital|software|company|studio|design|agency|"
    "photos|photography|garden|farm|kitchen|cafe|rocks|guru|expert|today|news|tools|guide|"
    "press|plus|best|fun|games|art|bio|eco|green|blue|red|pink|black|moe|gay|wtf|rip|uno|icu|"
    "buzz|cam|win|bid|vip|men|mom|dad|pizza|beer|wine|coffee|sbs|cfd|bar|pub|coop|museum|"
    "aero|mobi|tel|asia|cat|post|travel|xxx|gov|edu|mil|int|london|scot|wales|cymru|nyc|"
    "berlin|paris|amsterdam|support|center|care|earth|city|land|estate|casa|homes|cottage|"
    "villa|lodge|lab|fyi|gmbh|ink|pics|tips|social|chat|codes|computer|energy|exchange|"
    "foundation|haus|institute|limited|ltd|management|marketing|party|review|science|stream|"
    "trade|date|faith|racing|download|loan|accountant|cricket|corp|intranet|private"
)
DOMAIN = re.compile(rf"(?<![\w-])(?:[\w-]+\.)+(?:{TLDS})(?![A-Za-z0-9])", re.IGNORECASE)
# A host in a URL or an email address is a domain whatever its ending is.
HOST = re.compile(
    r"(?:://(?:[^/@\s\"'<>]*@)?|[\w.+-]+@)((?:[\w-]+\.)+[A-Za-z]{2,})(?![A-Za-z0-9])"
)
# Runs that may hold an IPv6 address, and the group a public or link-local one starts with.
HEX_RUN = re.compile(r"[0-9A-Fa-f:]{3,}")
FIRST_GROUP = re.compile(r"(?:^|(?<=:))(?:[23][0-9A-Fa-f]{3}|[Ff][Ee]80):")

# Allowed with any name in front of them.
EXAMPLE_DOMAINS = (
    "example.com",
    "example.net",
    "example.org",
    "example.co.uk",
    "example.internal",
)
EXAMPLE_ENDINGS = (".example", ".test", ".invalid", ".localhost")
# Public services the code, the workflows and the docs point at. Exact names only.
SERVICES = (
    "api.cloudflare.com",
    "docs.renovatebot.com",
    "ghcr.io",
    "github.com",
    "www.w3.org",
)
LOCKFILES = ("uv.lock", "node/package-lock.json")
LOCKFILE_HOSTS = ("files.pythonhosted.org", "pypi.org", "registry.npmjs.org")

# Values that are already in the tests and code. Each holds only in the files named.
_REDACT = "src/homelab_inventory/diagram/redact.py"
_DEMO = "tests/test_demo.py"
_PROXMOX = "tests/test_proxmox.py"
_SANITISE = "tests/test_sanitise.py"
_SHARE = "tests/test_share.py"
EXCEPTIONS: dict[str, set[str]] = {
    # Links inside the licence text.
    "fsf.org": {"LICENSE"},
    "www.gnu.org": {"LICENSE"},
    # Public addresses the tests need: nothing from a documentation range counts as public.
    "1.2.3.4": {
        "tests/test_cloudflare.py",
        "tests/test_leaks.py",
        "tests/test_run.py",
        "tests/test_unifi.py",
        _SANITISE,
    },
    "8.8.8.8": {_DEMO, _SANITISE},
    "9.9.9.9": {
        "tests/test_leaks.py",
        "tests/test_overrides.py",
        "tests/test_render.py",
        _SANITISE,
    },
    "172.40.0.0": {_SANITISE},
    "172.40.0.5": {_SANITISE},
    # Made-up MACs.
    "00:11:22:33:44:55": {_DEMO},
    "02:42:00:00:00:09": {_PROXMOX},
    "aa:bb:cc:00:00:01": {_PROXMOX},
    "aa:bb:cc:00:00:02": {_PROXMOX},
    "aa:bb:cc:dd:ee:dc": {_SHARE},
    "aa:bb:cc:dd:ee:ff": {_SANITISE, _SHARE},
    # Dynamic DNS services that the share copy knows about.
    "ddns.net": {_REDACT},
    "duckdns.org": {_REDACT},
    "dyndns.org": {_REDACT},
    "github.io": {_REDACT},
    "myds.me": {_REDACT},
    "pages.dev": {_REDACT},
    "synology.me": {_REDACT},
    "workers.dev": {_REDACT},
    # Made-up names under real endings, and one name in code that only looks like a domain.
    "abc.cfargotunnel.com": {"tests/sample.py"},
    "def.cfargotunnel.com": {"tests/sample.py"},
    "app.1.2.3.4.nip.io": {_SANITISE},
    "app.public-unnamed.nip.io": {_SANITISE},
    "web1.8.8.8.8.nip.io": {_SANITISE},
    "webdns.nip.io": {_SANITISE},
    "webpublic-unnamed.nip.io": {_SANITISE},
    "me.duckdns.org": {_SHARE},
    "photos.me.duckdns.org": {_SHARE},
    "photos.abc.io": {_SHARE},
    "other.github.io": {_SHARE},
    "someone.github.io": {"tests/test_diagram_model.py"},
    "nas.acme.biz": {_DEMO},
    "nas.local": {"tests/test_diagram_views.py"},
    # The Pages site that .github/workflows/pages.yml publishes.
    "modem7.github.io": {"README.md", "tests/test_pages_site.py"},
    # Cloudflare's tunnel suffix, and two more names that are only code or a lockfile key.
    "cfargotunnel.com": {"src/homelab_inventory/link.py"},
    "package.dev": {"uv.lock"},
    "self.app": {"src/homelab_inventory/diagram/model.py"},
    "views.lan": {"src/homelab_inventory/diagram/tabs.py"},
}

# Ignored by git: left out when there is no .git to say what is tracked.
IGNORED = {
    ".claude",
    ".desloppify",
    ".git",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "demo-homelab",
    "node_modules",
}


@dataclass(frozen=True)
class Finding:
    file: str
    line: int  # 0: the file's name, or the file as a whole
    kind: str
    # Never shown: a test log must not repeat a real value.
    value: str = field(repr=False, default="")


def reserved_domain(name: str) -> bool:
    name = name.lower()
    return name.endswith(EXAMPLE_ENDINGS) or any(
        name == d or name.endswith("." + d) for d in EXAMPLE_DOMAINS
    )


def _address(text: str):
    try:
        return ipaddress.ip_address(text)
    except ValueError:
        return None


def _public(address) -> bool:
    if address.is_multicast or any(address in network for network in RESERVED):
        return False
    return address.is_global


def _mac_in(address) -> str | None:
    """The MAC a link-local or public IPv6 address was made from, as 12 hex digits."""
    low = address.packed[8:]
    if low[3:5] != b"\xff\xfe":
        return None
    return (bytes([low[0] ^ 2]) + low[1:3] + low[5:]).hex()


def _values(text: str):
    """(kind, value) for everything in `text` that is not made for examples."""
    for found in IPV4.findall(text):
        address = _address(found)
        if address and _public(address):
            yield "public IPv4 address", found
    for run in HEX_RUN.findall(text):
        # "ipv6:::ffff:..." leaves the label's last digit on the run.
        whole = re.sub(r"^[0-9A-Fa-f]:(?=::)", "", run)
        mapped = getattr(_address(whole), "ipv4_mapped", None)
        if mapped and _public(mapped):
            yield "public IPv4-mapped address", whole
            continue
        start = FIRST_GROUP.search(run)
        if not start:
            continue
        found = run[start.start() :]
        if found.endswith(":") and not found.endswith("::"):
            found = found[:-1]
        address = _address(found)
        if not address:
            continue
        mac = _mac_in(address)
        if _public(address):
            yield "public IPv6 address", found
        elif mac and not mac.startswith(MAC_BLOCK):
            yield "MAC inside an IPv6 address", found
    for found in MAC.findall(text) + DOTTED_MAC.findall(text) + BARE_MAC.findall(text):
        if not re.sub(r"[^0-9a-f]", "", found.lower()).startswith(MAC_BLOCK):
            yield "MAC address", found
    for found in {*DOMAIN.findall(text), *HOST.findall(text)}:
        if found.lower() not in SERVICES and not reserved_domain(found):
            yield "domain", found


def _allowed(value: str, name: str) -> bool:
    value = value.lower()
    if name in LOCKFILES and value in LOCKFILE_HOSTS:
        return True
    # This file has to hold its own lists.
    if name == "tests/leak_guard.py" and (value in EXCEPTIONS or value in LOCKFILE_HOSTS):
        return True
    return name in EXCEPTIONS.get(value, ())


def tracked(root: Path) -> list[str]:
    """The files git tracks in `root`; without a .git, every file outside the ignored folders."""
    if (root / ".git").exists():
        listed = subprocess.run(
            ["git", "ls-files", "-z"], cwd=root, check=True, capture_output=True
        ).stdout
        return [name for name in listed.decode("utf-8").split("\0") if name]
    out = []
    for folder, folders, files in os.walk(root):
        links = [d for d in folders if os.path.islink(os.path.join(folder, d))]
        folders[:] = [d for d in folders if d not in IGNORED]
        out += [(Path(folder) / f).relative_to(root).as_posix() for f in files + links]
    return sorted(out)


def _read(path: Path) -> str | None:
    if path.is_symlink():
        return os.readlink(path)
    data = path.read_bytes()
    if b"\0" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def scan(root: Path) -> list[Finding]:
    names = tracked(root)
    if not names:
        raise RuntimeError(f"no files to check in {root}")
    out = []
    for name in names:
        text = _read(root / name)
        if text is None:
            out.append(Finding(name, 0, "not UTF-8 text, so it cannot be checked"))
            text = ""
        for number, line in enumerate([name, *text.splitlines()]):
            out += [
                Finding(name, number, kind, value)
                for kind, value in _values(line)
                if not _allowed(value, name)
            ]
    return out


def stale(root: Path, exceptions: dict[str, set[str]]) -> list[tuple[str, str]]:
    """The exceptions that no longer match a whole value in their file."""
    out = []
    for value, names in exceptions.items():
        for name in sorted(names):
            text = _read(root / name) if (root / name).is_file() else None
            if value not in {found.lower() for _, found in _values(f"{name}\n{text or ''}")}:
                out.append((value, name))
    return out


def report(findings: list[Finding]) -> list[str]:
    return sorted({f"{f.file}:{f.line}: {f.kind}" for f in findings})
