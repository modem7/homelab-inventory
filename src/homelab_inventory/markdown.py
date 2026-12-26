# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Just enough Markdown to write safe, stable tables."""

import re

SPECIAL = re.compile(r"([\\`*_~\[\]<>|#])")


def text(value) -> str:
    """One line of plain text: nothing in a record can become markup."""
    return SPECIAL.sub(r"\\\1", " ".join(str(value).split()))


def cell(value) -> str:
    if isinstance(value, (list, tuple, set)):
        return ", ".join(text(v) for v in value) or "-"
    return text(value) if str(value) else "-"


def table(headings, rows, empty="None found.") -> str:
    if not rows:
        return empty
    lines = [headings, ["---"] * len(headings)]
    lines += [[cell(v) for v in row] for row in rows]
    return "\n".join(f"| {' | '.join(line)} |" for line in lines)


def page(title: str, *blocks: str) -> str:
    return "\n\n".join([f"# {title}", *(b for b in blocks if b)]) + "\n"


def bullets(items, empty="None found.") -> str:
    return "\n".join(f"- {text(i)}" for i in items) or empty
