"""The rules for what may be committed: only addresses, MACs and domains made for examples.

- MACs: only the documentation block 00:00:5E:00:53:00/24, also inside a link-local address.
- IP addresses: a public one must be in a documentation range.
- Domains: only names made for examples and the services in SERVICES.

A domain is a dotted word with one of the endings in TLDS, or anything after `://` or `@`.
Every file is read, lockfiles, SVG and HTML included. A file that is not UTF-8 text fails.
The registry hosts in LOCKFILE_HOSTS are allowed in the two lockfiles and nowhere else.
This cannot know machine names, or find a value that is encoded or split up.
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
# Endings that make a dotted word a domain. Endings that are also file types or common
# property names (py, sh, md, host, name, network, page, link) are left out.
TLDS = (
    "com|net|org|io|uk|dev|app|me|co|de|us|info|xyz|cloud|tv|test|example|invalid|home|lan|"
    "local|localdomain|internal|arpa|biz|online|site|tech|email|ai|eu|fr|nl|ie|au|ca|nz|ch|"
    "se|no|es|gg|cc|ws|live|club|shop|store|blog|wiki|zone|space|world|life|work"
)
DOMAIN = re.compile(rf"(?<![\w.-])(?:[\w-]+\.)+(?:{TLDS})(?![\w-])", re.IGNORECASE)
# A host in a URL or an email address is a domain whatever its ending is.
HOST = re.compile(
    r"(?:://(?:[^/@\s\"'<>]*@)?|[\w.+-]+@)((?:[\w-]+\.)+[A-Za-z]{2,})(?![\w-])"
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
    for found in MAC.findall(text) + DOTTED_MAC.findall(text):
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


def report(findings: list[Finding]) -> list[str]:
    return sorted({f"{f.file}:{f.line}: {f.kind}" for f in findings})
