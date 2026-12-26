# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Draw one layout as SVG."""

import base64
import hashlib
import re
from html import escape

from .layout import CHAR, GAP, LINE, NAME, PAD, SMALL, TITLE, columns, label_size, node_dir

FONT = "DejaVu Sans Mono"  # embedded, for everything that is measured
MONO = f"'{FONT}', ui-monospace, Menlo, Consolas, monospace"
SANS = "system-ui, -apple-system, 'Segoe UI', sans-serif"
BACK, INK, MUTED, PANEL, SOFT = "#2D2D2D", "#EDEDED", "#B8B8B8", "#383838", "#9a9a9a"
LINEC = "#555555"
# Neutral greys, told apart by shade and dash. Amber and red mean "look at this".
LIGHT, MID, DIM = "#EDEDED", "#a6a6a6", "#7c7c7c"
AMBER, RED = "#e0a83a", "#ef6b64"
OTHER = ("#d0d0d0", "#b0b0b0", "#909090", "#c4c4c4")
# tone: (colour, dash pattern, what the legend says)
TONES = {
    "web": (MID, "", "Web traffic"),
    "backup": (LIGHT, "8 4", "Backups and storage"),
    "security": (MID, "2 4", "Security alerts and decisions"),
    "public": (MID, "", "Public requests, through Cloudflare"),
    "login": (LIGHT, "", "Behind a login"),
    "open": (AMBER, "", "No Traefik login"),
    "allow": (MID, "8 4", "IP allow list"),
    "lan": (DIM, "2 4", "LAN only"),
    "direct": (RED, "4 3", "Bypasses Traefik"),
    "published": (MID, "", "Published by Traefik"),
    "shared": (DIM, "4 3", "On a network Traefik is on"),
}
RADIUS = 8


def colours(model) -> dict[str, str]:
    """One colour per flow kind, in a fixed order."""
    out, extra = {}, 0
    for flow in sorted({e.flow for e in model.edges}):
        if flow in TONES:
            out[flow] = TONES[flow][0]
        else:
            out[flow] = OTHER[extra % len(OTHER)]
            extra += 1
    return out


def font_face() -> str:
    font = node_dir() / "node_modules/dejavu-fonts-ttf/ttf/DejaVuSansMono.ttf"
    data = base64.b64encode(font.read_bytes()).decode()
    source = f"url(data:font/ttf;base64,{data}) format('truetype')"
    return f"@font-face{{font-family:'{FONT}';src:{source}}}"


def _timing(key: str) -> tuple[float, float]:
    seed = int(hashlib.sha256(key.encode()).hexdigest()[:8], 16)
    return 3 + seed % 300 / 100, seed % 500 / 100


# Characters XML cannot hold at all, escaped or not.
CONTROL = re.compile(r"[^\t\n\r\x20-퟿-�\U00010000-\U0010ffff]")


def _escape(value: str) -> str:
    return escape(CONTROL.sub("", value))


def _text(x, y, value, size, fill, extra="") -> str:
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}"{extra}>'
            f"{_escape(value)}</text>")  # fmt: skip


def _rect(x, y, w, h, rx, fill, extra="") -> str:
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}"{extra}/>'


FIXED = ' class="fixed"'  # our own words, which the leak check skips
MIDDLE = ' text-anchor="middle"'


def _path(points) -> str:
    """The right-angled line with its corners rounded off."""
    points = [p for n, p in enumerate(points) if n == 0 or p != points[n - 1]]
    out = [f"M {points[0][0]} {points[0][1]}"]
    for (ax, ay), (bx, by), (cx, cy) in zip(points, points[1:], points[2:], strict=False):
        before = abs(bx - ax) + abs(by - ay)
        after = abs(cx - bx) + abs(cy - by)
        r = min(RADIUS, before / 2, after / 2)
        if r <= 0:
            continue
        x1, y1 = bx + (ax - bx) * r / before, by + (ay - by) * r / before
        x2, y2 = bx + (cx - bx) * r / after, by + (cy - by) * r / after
        out.append(f"L {round(x1, 1)} {round(y1, 1)} Q {bx} {by} {round(x2, 1)} {round(y2, 1)}")
    out.append(f"L {points[-1][0]} {points[-1][1]}")
    return " ".join(out)


def _box(box, every: bool, accent: str) -> str:
    item = box.item
    group = bool(item.children)
    x, y, w, h = box.x, box.y, box.width, box.height
    stroke = f' stroke="{accent if item.focal else LINEC}" stroke-width="1"'
    if item.stale or group:
        stroke += ' stroke-dasharray="4 4"'
    out = [f'<g class="box{" dim" if item.dim else ""}" data-id="{item.id}">']
    if item.focal:
        for delay in ("", " p2"):
            ring = f' class="pulse{delay}" stroke="{accent}" stroke-width="1.2"'
            out.append(_rect(x, y, w, h, 8, "none", ring))
    if group:
        out.append(_rect(x, y, w, h, 10, "rgba(255,255,255,0.025)", stroke))
    else:
        out.append(_rect(x, y, w, h, 8, PANEL))  # opaque, so lines never show through
        out.append(_rect(x, y, w, h, 8, "#424242" if item.focal else PANEL, stroke))
        out.append(_rect(round(x + 8, 1), y + 10, 3, round(h - 20, 1), 1.5, accent))
    rows = [(item.about, FIXED)] if item.about else []
    if item.summary:
        rows.append((item.summary, FIXED if item.count else ""))
    if item.stale:
        rows.append((f"stale: {item.stale}", FIXED))
    cols = columns(item.apps) if every or item.listed else []
    centre = round(x + w / 2, 1)
    used = TITLE + LINE * len(rows) + (GAP / 2 + LINE * max(len(p) for _, p in cols) if cols else 0)
    # A group's own words sit at its top, above its children.
    base = y + PAD + TITLE - 2 if group else y + (h - used) / 2 + TITLE - 2
    base = round(base, 1)
    mark = MIDDLE + f' font-family="{SANS}" font-weight="600"' + (FIXED if item.fixed else "")
    out.append(_text(centre, base, item.label, TITLE, INK, mark))
    for row, fixed in rows:
        base = round(base + LINE, 1)
        out.append(_text(centre, base, row, SMALL, MUTED, MIDDLE + fixed))
    if cols:
        base = round(base + GAP / 2, 1)
        left = round(centre - (sum(cw for cw, _ in cols) + GAP * (len(cols) - 1)) / 2, 1)
        for width, part in cols:
            for row, (name, _, running) in enumerate(part, 1):
                faded = "" if running else ' opacity="0.45"'
                out.append(_text(left, round(base + row * LINE, 1), name, NAME, INK, faded))
            left = round(left + width + GAP, 1)
    out.append("</g>")
    return "".join(out)


def _frames(model, plan, headings) -> dict:
    """column -> (x, y, width, height) of the frame around its cards.

    Columns stand side by side, or lie in rows when the drawing reads from the top.
    """
    top = {i.id for i in model.items}
    found = {}
    for box in plan.boxes:
        if box.item.id not in top:
            continue
        x1, y1, x2, y2 = found.get(box.item.column, (box.x, box.y, box.x, box.y))
        right, bottom = box.x + box.width, box.y + box.height
        found[box.item.column] = (min(x1, box.x), min(y1, box.y), max(x2, right), max(y2, bottom))
    out = {}
    for column, (x1, y1, x2, y2) in found.items():
        width = max(x2 - x1, headings.get(column, 0)) + 24
        if model.down:
            out[column] = (round(x1 - 12, 1), round(y1 - 22, 1), round(width, 1),
                           round(y2 - y1 + 34, 1))  # fmt: skip
        else:
            out[column] = (round(x1 - 12, 1), 28, round(width, 1), round(plan.height - 36, 1))
    return out


def _tone(edge) -> str:
    return edge.tone or edge.flow


def _accents(model, palette) -> dict[str, str]:
    """The bar on each card: its own tone, else that of the lines touching it."""
    order = {"security": 0, "backup": 1}
    touching = {}
    for edge in sorted(model.edges, key=lambda e: order.get(e.flow, 2)):
        for end in (edge.source, edge.target):
            touching.setdefault(end, _tone(edge))

    def colour(tone):
        return TONES[tone][0] if tone in TONES else palette.get(tone, DIM)

    return {i.id: colour(i.tone or touching.get(i.id, "lan")) for i in model.walk()}


def _packet(path, colour, key) -> str:
    dur, begin = _timing(key)
    timing = f'dur="{dur:.2f}s" begin="{begin:.2f}s" repeatCount="indefinite"'
    return (f'<g class="packet" opacity="0"><circle r="7" fill="{colour}" opacity="0.22"/>'
            f'<circle r="3" fill="{colour}"/>'
            f'<animateMotion {timing} calcMode="linear" keyTimes="0;0.7;1" keyPoints="0;1;1" '
            f'path="{path}"/><animate attributeName="opacity" {timing} values="0;1;1;0;0" '
            'keyTimes="0;0.05;0.65;0.7;1"/></g>')  # fmt: skip


def draw(model, plan, *, every=False, moving=True, font="", title="Homelab", slug="d") -> str:
    """`font` is the @font-face rule; leave it empty where the page already has it.

    `slug` keeps ids apart when several drawings share one page.
    """
    palette = colours(model)
    accents = _accents(model, palette)
    frames = _frames(model, plan, {})
    heading_width = {c: len(model.headings[c]) * SMALL * (CHAR + 0.14) + 12 for c in frames}
    tones = []  # legend rows: (tone, flow)
    for edge, _ in plan.lines:
        if (_tone(edge), edge.flow) not in tones:
            tones.append((_tone(edge), edge.flow))
    tones.sort(key=lambda t: (list(TONES).index(t[0]) if t[0] in TONES else len(TONES), t))
    keys = []
    for tone, flow in tones:
        said = TONES[tone][2] if tone in TONES else flow
        keys.append((tone, flow, said, 44 + len(said) * SMALL * CHAR + 24))
    content = max((f[0] + heading_width[c] for c, f in frames.items()), default=0)
    w = max(plan.width, content + 20, max((k[3] for k in keys), default=0) + 40)
    rows, x = [], 20
    for key in keys:
        if x > 20 and x + key[3] > w:
            x = 20
        if x == 20:
            rows.append([])
        rows[-1].append((x, key))
        x += key[3]
    w = round(w, 1)
    foot = 24 + 20 * len(rows) if rows else 0
    h = round(plan.height + foot, 1)
    ids = f"{slug}-title {slug}-desc"
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" '
        f'height="{h}" role="img" aria-labelledby="{ids}" font-family="{_escape(MONO)}">',
        f'<title id="{slug}-title">{_escape(title)}</title>',
        f'<desc id="{slug}-desc" class="fixed">Boxes joined by lines that show what reaches '
        "what. Moving dots show the direction.</desc>",
        f"<style>{font}.dim{{opacity:.5}}"
        ".pulse{transform-box:fill-box;transform-origin:center;opacity:0;"
        "animation:pulse 3.2s ease-out infinite}.pulse.p2{animation-delay:1.6s}"
        "@keyframes pulse{0%{opacity:.55;transform:scale(1)}"
        "100%{opacity:0;transform:scale(1.18,1.3)}}"
        "@media (prefers-reduced-motion:reduce),print{.packet{display:none}"
        ".pulse{animation:none}}</style><defs>",
    ]
    used = {tone: TONES[tone][0] if tone in TONES else palette[flow] for tone, flow in tones}
    markers = {colour: f"{slug}-a{n}" for n, colour in enumerate(dict.fromkeys(used.values()))}
    for colour, ident in markers.items():
        out.append(f'<marker id="{ident}" markerWidth="8" markerHeight="6" refX="7" refY="3" '
                   'orient="auto" markerUnits="userSpaceOnUse">'
                   f'<polygon points="0 0, 8 3, 0 6" fill="{colour}"/></marker>')  # fmt: skip
    out.append(f'<pattern id="{slug}-dots" width="24" height="24" patternUnits="userSpaceOnUse">'
               '<circle cx="1" cy="1" r="0.9" fill="rgba(255,255,255,0.06)"/></pattern></defs>')
    out.append(f'<rect width="100%" height="100%" fill="{BACK}"/>')
    out.append(f'<rect width="100%" height="100%" fill="url(#{slug}-dots)"/>')
    for column, (left, top_, width, height) in sorted(_frames(model, plan, heading_width).items()):
        out.append(_rect(left, top_, width, height, 10, "rgba(255,255,255,0.025)",
                         ' stroke="rgba(255,255,255,0.16)" stroke-width="0.8" '
                         'stroke-dasharray="4 4"'))  # fmt: skip
        heading = model.headings[column].upper()
        out.append(_rect(left + 8, top_ - 6, round(heading_width[column], 1), 12, 2, BACK))
        out.append(_text(left + 12, top_ + 3.5, heading, 9, SOFT,
                         ' class="zone" letter-spacing="0.14em"'))  # fmt: skip
    labels = []
    for edge, points in plan.lines:
        tone = _tone(edge)
        colour = used[tone]
        dash = TONES[tone][1] if tone in TONES else ""
        path = _path(points)
        dashed = f' stroke-dasharray="{dash}"' if dash else ""
        out.append(f'<g class="edge" data-id="{edge.id}" data-flow="{_escape(edge.flow)}">')
        end = f'marker-end="url(#{markers[colour]})"{dashed}'
        out.append(f'<path d="{path}" fill="none" stroke="{colour}" stroke-opacity="0.75" '
                   f'stroke-width="1.3" {end}/>')  # fmt: skip
        if moving:
            out.append(_packet(path, colour, edge.id + path))
        out.append("</g>")
        if edge.id in plan.labels:
            labels.append((edge, colour, plan.labels[edge.id]))
    out += [_box(box, every, accents[box.item.id]) for box in plan.boxes]
    for edge, colour, (x, y) in labels:
        said = edge.label or edge.note
        width, height = label_size(said)
        out.append(f'<g class="edge" data-id="{edge.id}" data-flow="{_escape(edge.flow)}">')
        out.append(_rect(x, y, width, height, 2, BACK))
        mark = MIDDLE + ' letter-spacing="0.06em"' + ("" if edge.label else FIXED)
        out.append(_text(round(x + width / 2, 1), round(y + 9, 1), said, 8.5, colour, mark))
        out.append("</g>")
    if rows:
        line = round(plan.height, 1)
        out.append(f'<line x1="20" y1="{line}" x2="{round(w - 20, 1)}" y2="{line}" '
                   'stroke="rgba(255,255,255,0.10)" stroke-width="0.8"/>')  # fmt: skip
    for n, row in enumerate(rows):
        y = round(plan.height + 20 + 20 * n, 1)
        for x, (tone, _, said, _width) in row:
            x = round(x, 1)
            colour, dash = used[tone], TONES[tone][1] if tone in TONES else ""
            dashed = f' stroke-dasharray="{dash}"' if dash else ""
            end = f'marker-end="url(#{markers[colour]})"{dashed}'
            out.append(f'<line x1="{x}" y1="{y}" x2="{x + 28}" y2="{y}" stroke="{colour}" '
                       f'stroke-width="1.3" {end}/>')  # fmt: skip
            mark = FIXED if tone in TONES else ""
            out.append(_text(round(x + 36, 1), round(y + 3, 1), said, SMALL, MUTED, mark))
    out.append("</svg>")
    return "".join(out) + "\n"
