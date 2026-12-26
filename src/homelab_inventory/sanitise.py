# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
import ipaddress
import re

# A whole dotted number run, so a digit label before an address cannot hide it.
IPV4 = re.compile(r"(?<!\d)\d+(?:\.\d+){3,}")
# IPv4 on its own, or any run with two or more colons that may hold an IPv6 address.
CANDIDATE = re.compile(rf"(?:[0-9A-Fa-f.]*:){{2,}}[0-9A-Fa-f.]*|{IPV4.pattern}")
UNNAMED = "public-unnamed"


def _private(ranges):
    """Subnets outside RFC 1918 that are only used inside the homelab."""
    networks = [ipaddress.ip_network(r) for r in ranges]
    for network in networks:
        if network.prefixlen < (8 if network.version == 4 else 32):
            raise ValueError(f"private_ranges entry is too wide: {network}")
    return networks


def sanitise(records: dict, names: dict, private=()) -> tuple[dict, int]:
    kept = _private(private)
    lookup = {}
    for ip, name in names.items():
        lookup[ipaddress.ip_address(ip)] = name
    unnamed = 0

    def role(text):
        """The replacement for one address, or None if text is not an address."""
        nonlocal unnamed
        try:
            address = ipaddress.ip_address(text)
        except ValueError:
            return None
        # 6to4, Teredo and IPv4-mapped forms carry an IPv4 address inside them.
        teredo = getattr(address, "teredo", None)
        embedded = (
            getattr(address, "ipv4_mapped", None)
            or getattr(address, "sixtofour", None)
            or (teredo and teredo[1])
        )
        if embedded and (embedded.is_global or getattr(address, "ipv4_mapped", None)):
            address = embedded
        if not address.is_global or any(address in network for network in kept):
            return text
        if address in lookup:
            return lookup[address]
        unnamed += 1
        return UNNAMED

    def dotted(match):
        parts = match.group(0).split(".")
        windows = [".".join(parts[i : i + 4]) for i in range(len(parts) - 3)]
        public = []
        for window in windows:
            try:
                address = ipaddress.ip_address(window)
            except ValueError:
                continue
            if address.is_global and not any(address in network for network in kept):
                public.append((address not in lookup, window))
        # A longer run with a public address in it is replaced whole.
        return role(min(public, key=lambda p: p[0])[1]) if public else match.group(0)

    def replace(match):
        text, head = match.group(0), ""
        before = match.string[match.start() - 1 : match.start()]
        if ":" in text and (before.isalnum() or before == "_"):
            # The first part is the end of a label such as "ipv6:" or "source:".
            first, colon, text = text.partition(":")
            head = first + colon
        for _ in range(3):
            tail = text[-1:] if text[-1:] in (":", ".") else ""
            for body, rest in ((text, ""), (text[: len(text) - len(tail)], tail)):
                found = role(body)
                if found is not None:
                    return head + found + rest
            first, colon, text = text.partition(":")
            head += first + colon
        # Not IPv6 (a MAC, say), but it may still hold an IPv4 address.
        return IPV4.sub(dotted, match.group(0))

    def image(value):
        """Keep the tag, which can look like an address; clean a registry host."""
        registry, slash, rest = value.partition("/")
        if slash and any(c in registry for c in ".:["):
            return CANDIDATE.sub(replace, registry) + slash + rest
        return value

    def walk(value):
        if isinstance(value, str):
            return CANDIDATE.sub(replace, value)
        if isinstance(value, list):
            return [walk(v) for v in value]
        if isinstance(value, dict):
            return {
                walk(k): image(v) if k == "image" and isinstance(v, str) else walk(v)
                for k, v in value.items()
            }
        return value

    return walk(records), unnamed
