# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
from dataclasses import dataclass, field
from urllib.parse import urlsplit, urlunsplit


class CollectorError(Exception):
    pass


@dataclass
class Result:
    records: list
    public_names: dict[str, str] = field(default_factory=dict)
    stale_hosts: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def require(env, key: str) -> str:
    value = (env.get(key) or "").strip().strip("\"'")
    if not value:
        raise CollectorError(f"{key} is not set")
    return value


def get(session, url: str, **params):
    response = session.get(url, params=params or None, timeout=20)
    response.raise_for_status()
    return response


def clean_url(value: str) -> str:
    """Drop the login, query and fragment from a URL; they can hold secrets."""
    if "://" not in value:
        return value
    try:
        parts = urlsplit(value)
    except ValueError:
        return ""
    return urlunsplit((parts.scheme, parts.netloc.rpartition("@")[2], parts.path, "", ""))
