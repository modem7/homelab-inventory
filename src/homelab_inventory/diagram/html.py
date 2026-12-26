# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""The self-contained interactive page."""

import json
from html import escape
from pathlib import Path

from . import every, summary
from . import tabs as sheets
from .svg import BACK, INK, LINEC, MONO, MUTED, PANEL, SANS, SOFT, colours

SERIF = "'Iowan Old Style', 'Palatino Linotype', Georgia, serif"
STYLE = f"""
*{{box-sizing:border-box}}
body{{margin:0;background:{BACK};color:{INK};font-family:{SANS};font-size:13px}}
header{{padding:28px 32px 0}}
.eyebrow{{font-family:{MONO};font-size:11px;letter-spacing:.18em;text-transform:uppercase;
  color:{MUTED};margin:0 0 6px}}
h1{{font-family:{SERIF};font-size:32px;font-weight:400;margin:0 0 6px}}
.sub{{color:{MUTED};font-size:14px;margin:0 0 20px}}
nav{{display:flex;flex-wrap:wrap;gap:10px;align-items:center;padding-bottom:16px}}
button,input[type=search]{{font:inherit;color:{INK};background:{PANEL};
  border:1px solid {LINEC};border-radius:6px;padding:6px 12px}}
input[type=search]{{width:24em;max-width:100%}}
button[aria-pressed=true]{{border-color:{INK};background:#454545}}
input[type=checkbox]{{accent-color:{SOFT}}}
main{{display:flex;gap:16px;padding:0 32px 32px;align-items:flex-start}}
#views{{flex:1;min-width:0;overflow-x:auto}}
#views svg{{display:block;height:auto;margin:0 auto;border-radius:10px}}
#views svg.e-lines{{margin:0}}
#side{{width:320px;flex:none;position:sticky;top:16px;max-height:calc(100vh - 32px);
  overflow:auto;background:{PANEL};border:1px solid {LINEC};border-radius:8px;padding:12px;
  overflow-wrap:anywhere;color:{MUTED}}}
#side h2,#side h3{{color:{INK};font-weight:600}}
.box{{cursor:pointer}}
.picked .box:not(.on),.picked .edge:not(.on){{opacity:.2}}
@media print{{nav,#side{{display:none}}#views{{overflow:visible}}svg{{width:100%;height:auto}}}}
"""
# Our own words only: nothing here is checked for leaks.
HEADINGS = {
    "summary": ("Homelab at a glance", "What we run, how it is protected, and what needs a look."),
    "access": ("What can be reached, and what stands in front of it",
               "Visitors come in through Cloudflare and Traefik. Apps are grouped by the "
               "login they sit behind."),
    "networks": ("Which Docker networks Traefik is on",
                 "Every network on every Docker host. A dot marks an app Traefik publishes."),
    "overview": ("The machines, and what moves between them",
                 "Web traffic on its way in and backups on their way out. Guests with "
                 "little to show share a card."),
    "every": ("Every app, and where it runs",
              "Boxes are servers. The dot shows what an app is for."),
}


def _data(views) -> str:
    out = {
        key: {
            "boxes": {i.id: {"label": i.label, "apps": i.apps, "details": i.details}
                      for i in model.walk()},
            "entries": model.entries,
        }
        for key, _, model, _ in views
    }  # fmt: skip
    out["order"] = [key for key, _, _, _ in views]
    text = json.dumps(out, sort_keys=True)
    return text.replace("<", "\\u003c")  # nothing in a record can close the script


def script() -> str:
    return (Path(__file__).parent / "page.js").read_text(encoding="utf-8")


def document(views, font: str, title="Homelab", headings=HEADINGS) -> str:
    """`views` is [(key, tab name, model, SVG without its own font rule)], first one shown."""
    filters = "".join(
        f'<label style="color:{colour}"><input type="checkbox" checked '
        f'data-filter="{escape(flow)}"> {escape(flow)}</label>'
        for flow, colour in colours(views[-1][2]).items()
    )
    unused = "" if any(m.entries for _, _, m, _ in views) else " hidden"  # nothing to find
    options = "".join(
        f'<option value="{escape(label)}">'
        for label in sorted({e["label"] for _, _, model, _ in views for e in model.entries})
    )
    tabs = "".join(
        f'<button data-view="{key}" aria-pressed="{str(n == 0).lower()}">{escape(name)}</button>'
        for n, (key, name, _, _) in enumerate(views)
    )
    panes = "".join(
        f'<div data-pane="{key}"{"" if n == 0 else " hidden"}>{drawing}</div>'
        for n, (key, _, _, drawing) in enumerate(views)
    )
    heads = "".join(
        f'<div data-head="{key}"{"" if n == 0 else " hidden"}>'
        f'<p class="eyebrow">{escape(title)} · {escape(name)}</p>'
        f"<h1>{escape(headings[key][0])}</h1>"
        f'<p class="sub">{escape(headings[key][1])}</p></div>'
        for n, (key, name, _, _) in enumerate(views)
    )
    return f"""<!doctype html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<style>{font}{STYLE}{summary.STYLE}{every.STYLE}{sheets.STYLE}</style>
</head>
<body{' class="summary"' if views[0][0] == "summary" else ""}>
<header>
{heads}
<nav>
{tabs}
<input type="search" id="search" list="names" placeholder="Find a hostname, app or machine"{unused}>
<datalist id="names">{options}</datalist>
{filters}
<button data-zoom="fit">Fit width</button>
<button data-zoom="out" aria-label="Zoom out">−</button>
<button data-zoom="in" aria-label="Zoom in">+</button>
</nav>
</header>
<main>
<div id="views">
{panes}
</div>
<aside id="side" hidden></aside>
</main>
<script type="application/json" id="data">{_data(views)}</script>
<script>
{script()}</script>
</body>
</html>
"""
