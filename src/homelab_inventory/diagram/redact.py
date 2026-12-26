# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Clean a view model before it is laid out, then check what was written."""

import ipaddress
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from xml.etree import ElementTree

from ..sanitise import CANDIDATE, IPV4, UNNAMED
from .every import OURS
from .model import BUILT_IN, GROUPS, OTHER

# A label such as "mac:" may come before; a further pair of hex digits may not.
MAC = re.compile(
    r"(?<![0-9A-Za-z])(?<!(?<![0-9A-Za-z])[0-9A-Fa-f]{2}[:-])"
    r"(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}(?![0-9A-Za-z]|[:-][0-9A-Fa-f]{2})"
)
CIDR = re.compile(rf"(?:{CANDIDATE.pattern})(?:/\d{{1,3}})?")
PORT = re.compile(
    # 443->443/tcp, 24400/tcp_udp
    r"(?<![\w.])(?:\d{1,5}->)?\d{1,5}(?:-\d{1,5})?/(?:tcp|udp)(?:_(?:tcp|udp))?(?!\w)"
    r"|(?<![\w.:-])[1-9]\d{1,4}:[1-9]\d{1,4}(?![\w.:])"  # 8080:80
    r"|:\d{1,5}(?!\d)"
    r"|\bports?\s*\d{2,5}(?!\d)",
    re.IGNORECASE,
)
# Letters of any script, and punycode, so internationalised names are found too.
HOSTNAME = re.compile(
    r"(?<![\w.-])(?:\*\.)?(?:[\w-]+\.)+(?:xn--[A-Za-z0-9-]+|[^\W\d_]{2,})(?![\w-])"
)
# Second levels under a two-letter country code, as in example.co.uk.
SECOND = ("ac", "co", "com", "gov", "ltd", "me", "net", "nhs", "org", "plc", "sch")
# Suffixes anybody can register under: the label before one is the owner's own.
SHARED = ("ddns.net", "duckdns.org", "dyndns.org", "github.io", "myds.me", "pages.dev",
          "synology.me", "workers.dev")  # fmt: skip


@dataclass
class Rules:
    addresses: bool = True  # remove them
    public_names: bool = True
    machine_names: bool = False
    names: dict = field(default_factory=dict)  # public hostname -> replacement
    domains: set = field(default_factory=set)
    machines: dict = field(default_factory=dict)  # machine name -> replacement


def _registered(name: str) -> str:
    parts = name.removeprefix("*.").split(".")
    if len(parts) > 2 and ".".join(parts[-2:]) in SHARED:
        return ".".join(parts[-3:])
    size = 3 if len(parts) > 2 and len(parts[-1]) == 2 and parts[-2] in SECOND else 2
    return ".".join(parts[-size:])


def rules(inventory, graph, keep=(), hide=(), kind="") -> Rules:
    """`kind` gives every hidden machine the same kind of alias, whatever it is."""
    out = Rules("addresses" not in keep, "public-names" not in keep, "machine-names" in hide)
    records = inventory["records"]
    public = set()
    for r in records["route"]:
        if r["kind"] != "port-forward":
            public |= {n.casefold() for n in HOSTNAME.findall(r["name"])}
        if r["kind"] in ("dns", "worker"):
            public |= {t.casefold() for t in r["targets"] if HOSTNAME.fullmatch(t)}
    out.domains = {_registered(n) for n in public if "." in n}
    used = set()
    for name in sorted(public, key=lambda n: (n.startswith("*."), n)):  # bare domain first
        base = _registered(name)
        short = "site" if name.removeprefix("*.") == base else name.removeprefix("*.").split(".")[0]
        alias, number = short, 1
        while alias in used:  # "photos-2" may be a real first label too
            number += 1
            alias = f"{short}-{number}"
        used.add(alias)
        out.names[name] = alias
    if out.machine_names:
        # An alias is one word, and never a real name: a name found inside a replacement
        # would look like a leak and stop every share copy.
        stores = {s["name"] for s in records["storage"]} | {j["storage"] for j in records["job"]}
        taken = stores | {c[key] for c in records["container"] for key in ("name", "host")}
        for machine in graph.machines.values():
            taken |= {machine.record["name"], *machine.record.get("aliases", [])}
        taken = {name.casefold() for name in taken}
        taken |= {part for name in taken for part in _parts(name)}
        counts = {}

        def fresh(own):
            word = kind or own
            counts[word] = counts.get(word, 0) + 1
            while f"{word}{counts[word]}" in taken:
                counts[word] += 1
            return f"{word}{counts[word]}"

        for ident in sorted(set(graph.canonical.values())):
            alias = fresh(graph.machines[ident].kind)
            for member, root in graph.canonical.items():
                if root == ident:
                    machine = graph.machines[member]
                    record = machine.record
                    # As written too: casefolding turns "ß" into "ss", which no pattern finds.
                    written = [record["name"], *record.get("aliases", [])]
                    for name in [*machine.names, *(w.lower() for w in written)]:
                        out.machines.setdefault(name, alias)
        # A container's host need not have a record of its own, and is still a machine.
        for host in sorted({c["host"] for c in records["container"]}):
            if host.casefold() not in out.machines:
                alias = fresh("docker")
                for name in (host.casefold(), host.lower()):
                    out.machines[name] = alias
        # A storage with no machine behind it is drawn under its own name.
        for store in sorted(filter(None, stores)):
            alias = fresh("storage")
            for name in (store.casefold(), store.lower()):
                out.machines.setdefault(name, alias)
        if out.addresses:  # what is left of "cedar:2375" still names the machine
            for name, alias in list(out.machines.items()):
                for part in _parts(name):
                    out.machines.setdefault(part, alias)
    return out


def _is_ip(value: str) -> bool:
    try:
        ipaddress.ip_network(value, strict=False)
    except ValueError:
        return False
    return True


def _split(value: str):
    """(before, address, after) for the address in a candidate, or None.

    As `sanitise` does: a label such as "source:" and a closing ":" or "." are not part of it.
    """
    head, text = "", value
    while text:
        tail = text[-1] if text[-1] in ":." else ""
        for body, after in ((text, ""), (text[: len(text) - len(tail)], tail)):
            if _is_ip(body):
                return head, body, after
        first, colon, text = text.partition(":")
        head += first + colon
    return None


def _address(match) -> str:
    value = match.group(0)
    if _is_ip(value):
        return "[address]"
    # "10.0.0.5:8080:80" looks like IPv6 to the pattern but still holds an address.
    cleaned = IPV4.sub(lambda m: "[address]" if _is_ip(m.group(0)) else m.group(0), value)
    found = None if cleaned != value else _split(value)
    return cleaned if found is None else f"{found[0]}[address]{found[2]}"


def _strip(text: str) -> str:
    """The text without addresses and ports."""
    text = MAC.sub("[mac]", text)
    text = CIDR.sub(_address, text).replace(UNNAMED, "[address]")
    return PORT.sub("", text)


def _parts(name: str) -> list[str]:
    """The words `_strip` leaves of a name that it cuts. A bare number names nothing."""
    left = _strip(name)
    if left == name:
        return []
    parts = (re.sub(r"^\W+|\W+$", "", p) for p in re.split(r"\[(?:mac|address)\]", left))
    return [p for p in parts if any(c.isalpha() for c in p)]


def _words(mapping):
    """One pattern that finds any key as a whole word, longest first."""
    keys = sorted(mapping, key=len, reverse=True)
    if not keys:
        return None
    return re.compile(
        rf"(?<![A-Za-z0-9])(?:{'|'.join(map(re.escape, keys))})(?![A-Za-z0-9])", re.IGNORECASE
    )


def renamer(r: Rules):
    """A function that swaps machine names for their aliases, when they are to be hidden."""
    machines = _words(r.machines) if r.machine_names else None

    def alias(match):
        found = match.group(0)
        return r.machines.get(found.casefold()) or r.machines.get(found.lower(), "[name]")

    return lambda text: machines.sub(alias, text) if machines else text


def cleaner(r: Rules):
    """A function that cleans one piece of text."""
    names = _words(r.names) if r.public_names else None
    rename = renamer(r)
    # A machine named like a hostname, an address or a port has to go before the rules below
    # shorten it, but only as a whole name: never as part of a longer hostname or address.
    hidden = r.machines if r.machine_names else ()
    cut = [n for n in hidden if "." in n or (r.addresses and _strip(n) != n)]
    either = "|".join(
        rf"(?<!\w:){re.escape(name)}(?!:\w)" if ":" in name else re.escape(name)
        for name in sorted(cut, key=len, reverse=True)
    )
    whole = (
        re.compile(
            rf"(?<![\w-])(?<![\w-]\.)(?:{either})"  # "*." may come before
            r"(?![\w-]|\.\w)",
            re.IGNORECASE,
        )
        if cut
        else None
    )

    def hostname(match):
        value = match.group(0).casefold()
        bare = value.removeprefix("*.")
        shared = any(bare.endswith(f".{suffix}") for suffix in SHARED)
        if not shared and _registered(bare) not in r.domains:
            return match.group(0)
        if value in r.names:
            return r.names[value]
        # A whole domain has no first label to keep: that label is the name.
        return "site" if bare == _registered(bare) else bare.split(".")[0]

    def clean(text: str) -> str:
        if whole:
            text = whole.sub(lambda m: rename(m.group(0)), text)
        if r.addresses:
            text = _strip(text)
        if r.public_names:
            # Whole hostnames first, so a deeper one keeps its own first label.
            text = HOSTNAME.sub(hostname, text)
            text = names.sub(lambda m: r.names[m.group(0).casefold()], text) if names else text
        return rename(text)

    return clean


def clean_image(image: str, clean, rename=str) -> str:
    """A tag can look like an address or a port, so only a registry host is cleaned.
    An app is often named after its machine, so `rename` covers the whole image."""
    registry, slash, rest = image.partition("/")
    if slash and any(c in registry for c in ".:["):
        image = clean(registry) + slash + rest
    return rename(image)


def apply(model, r: Rules):
    """Clean every piece of data in the model, in place. Our own words are left alone."""
    clean, rename = cleaner(r), renamer(r)

    def flow(value):
        return value if value in BUILT_IN else clean(value)

    for item in model.walk():
        if not item.fixed:
            item.label = clean(item.label)
        if item.group and item.group not in OURS:
            item.group = clean(item.group)  # named in overrides.yml
        item.note = clean(item.note)
        item.sub = clean(item.sub)
        item.chips = [(n if n in GROUPS else clean(n), count) for n, count in item.chips]
        item.apps = [(clean(n), clean_image(i, clean, rename), up) for n, i, up in item.apps]
        item.networks = [clean(n) for n in item.networks]
        details = []
        for head, text in item.details:
            if head == "Image":
                details.append((head, clean_image(text, clean, rename)))
                continue
            if r.addresses and head == "Addresses":
                continue
            if r.addresses and head == "Network":
                text = text.split()[0]
            if head.endswith(" link"):
                head = f"{flow(head.removesuffix(' link'))} link"
            details.append((head, clean(text)))
        item.details = details
    for edge in model.edges:
        edge.label, edge.flow = clean(edge.label), flow(edge.flow)
    for entry in model.entries:
        entry["label"] = clean(entry["label"])
    return model


def svg_text(drawing: str) -> str:
    """The data a drawing shows: not its markup, and not our own words."""
    root = ElementTree.fromstring(drawing)
    said = []
    for element in root.iter():
        ours = element.get("class") in ("zone", "fixed")
        if not ours and not element.tag.endswith(("style", "title")):
            flow = element.get("data-flow", "")
            said += [element.text or "", "" if flow in BUILT_IN else flow]
    return "\n".join(said)


class _Said(HTMLParser):
    """The text of our HTML, leaving out what is inside an element marked "fixed"."""

    def __init__(self):
        super().__init__()
        self.open, self.said = [], []  # open: whether each element is inside our own words

    def handle_starttag(self, tag, attrs):
        ours = "fixed" in (dict(attrs).get("class") or "").split()
        self.open.append(ours or bool(self.open and self.open[-1]))

    def handle_endtag(self, tag):
        if self.open:
            self.open.pop()

    def handle_data(self, data):
        if not (self.open and self.open[-1]):
            self.said.append(data)


def html_text(markup: str) -> str:
    """`svg_text` for the Summary tab. It must hold no element without an end tag."""
    reader = _Said()
    reader.feed(markup)
    reader.close()
    return "\n".join(reader.said)


def model_text(model, images=True) -> str:
    """Every piece of data the page holds, without keys, headings or our own words."""
    said = []
    for item in model.walk():
        said += ["" if item.fixed else item.label, item.note, item.sub, *item.networks]
        said += [name for name, _ in item.chips if name not in GROUPS]
        said += [name for name, _, _ in item.apps]
        if images:
            said += [image for _, image, _ in item.apps]
        for head, text in item.details:
            if images or head != "Image":
                said.append(text)
            if head.endswith(" link") and head.removesuffix(" link") not in BUILT_IN:
                said.append(head.removesuffix(" link"))
    for edge in model.edges:
        said += [edge.label, "" if edge.flow in BUILT_IN else edge.flow]
    said += [e["label"] for e in model.entries]
    return "\n".join(said)


def leaks(texts: dict, inventory, r: Rules, free=None) -> list[str]:
    """What should have gone but is still in these {file name: text}."""
    records = inventory["records"]
    wanted = set()
    if r.addresses:
        for kind in ("host", "guest"):
            for row in records[kind]:
                wanted |= set(row.get("addresses", [])) | set(row.get("macs", []))
        wanted |= {a for c in records["container"] for a in c["networks"].values()}
        wanted |= {n["subnet"] for n in records["network"]}
        wanted = {w for w in wanted if re.search(r"[.:]", w)}
    if r.public_names:
        wanted |= set(r.names) | r.domains
    if r.machine_names:
        wanted |= set(r.machines)
    found = []
    for name, text in sorted(texts.items()):
        for value in sorted(wanted):
            pattern = rf"(?<![A-Za-z0-9]){re.escape(value.casefold())}(?![A-Za-z0-9])"
            if re.search(pattern, text.casefold()):
                found.append(f"{name}: {value}")
    # An address from overrides.yml or a route target is in no record: find it by shape.
    if r.addresses:
        for name, text in sorted((free or {}).items()):
            shaped = MAC.findall(text)
            shaped += [m for m in IPV4.findall(text) if _is_ip(m)]
            split = (_split(m) for m in CANDIDATE.findall(text) if ":" in m)
            shaped += [found[1] for found in split if found]
            found += [f"{name}: {value}" for value in sorted(set(shaped))]
    return found


def counts(model, key: str):
    """Keep how many services there are, not what they are. In place; for the counts copy."""
    for item in model.walk():
        item.count = item.count or len(item.apps)
        item.apps = []
        item.networks = []
        item.chips = _our_chips(item.chips)
        item.details = [(h, t) for h, t in item.details if h not in SERVICE_HEADS]
    if key == "summary":
        for item in model.walk():
            item.details = _our_purposes([(h, _counted(h, t)) for h, t in item.details])
    kept = {item.id for item in model.walk()}
    model.edges = [e for e in model.edges if e.source in kept and e.target in kept]
    model.entries = [e for e in model.entries if e["box"] in kept]
    for entry in model.entries:
        entry["boxes"] = [b for b in entry["boxes"] if b in kept]
        entry["edges"] = [e for e in entry["edges"] if e in {x.id for x in model.edges}]
    return model


def _our_chips(chips) -> list:
    """A group the owner named may say what they run, so it counts as "Other"."""
    totals = {}
    for name, count in chips:
        name = name if name in GROUPS else OTHER
        totals[name] = totals.get(name, 0) + count
    return sorted(totals.items(), key=lambda chip: chip[0] == OTHER)


def _our_purposes(details) -> list:
    """`_our_chips` for the counted "Purpose" lines of the side panel."""
    out, other, at = [], 0, 0
    for head, text in details:
        if head == "Purpose":
            group, _, said = text.rpartition(": ")
            at = len(out)
            if group not in GROUPS or group == OTHER:
                other += int(said.split()[0])
                continue
            at += 1
        out.append((head, text))
    if other:
        out.insert(at, ("Purpose", f"{OTHER}: {other} service{'s' if other != 1 else ''}"))
    return out


# Details that name a service, a container or the address it is reached at.
SERVICE_HEADS = ("Route", "Runs with", "Image", "Web address", "Reached as", "Used for")


# Summary details that are a list of names. Each becomes how many there are.
NAME_LISTS = ("Sign in inside the app", "Public, read-only", "Sign-in page first",
              "No sign-in page at the front door", "Limited to approved addresses",
              "Reached without passing Traefik", "Of those, with their own sign-in",
              "No sign-in recorded")  # fmt: skip


def _counted(head: str, text: str) -> str:
    def services(names: str) -> str:
        n = len(names.split(", "))
        return f"{n} service{'s' if n != 1 else ''}"

    if head == "Purpose":
        group, _, names = text.rpartition(": ")
        return f"{group}: {services(names)}"
    if head == "App databases":
        return services(text).replace("service", "database")
    if head.startswith(NAME_LISTS):
        return services(text)
    return text
