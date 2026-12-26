# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Put the pieces together: the committed diagram, and the share copies."""

import re
from pathlib import Path

import yaml

from .. import overrides, store
from ..link import link
from . import every as every_tab
from . import html, publish, redact, summary, svg, tabs
from .condense import condense
from .layout import NodeError, layout, node
from .model import build, shown


def _models(inventory, graph, written, share=None):
    """(key, tab name, model, list every app), in tab order. All are drawn as HTML."""
    graph = shown(graph)
    top = summary.summary(
        inventory,
        graph,
        written.get("purposes", {}),
        share,
        own_login=written.get("own_login", []),
        public=written.get("public", []),
        groups=written.get("groups", []),
        backup_places=written.get("backup_places", []),
    )
    return [
        ("summary", "Summary", top, True),
        ("access", "Access", tabs.access(inventory, graph, written, share), True),
        ("networks", "Networks", tabs.networks(inventory, graph, written), True),
        ("overview", "Overview", tabs.overview(inventory, graph, written), False),
        ("every", "Every app", every_tab.every(inventory, graph, written, share), True),
    ]


def _drawn(models):
    def draw(key, model, every):
        if key == "summary":  # HTML, not a drawing
            return summary.draw(model)
        if key == "every":
            return every_tab.draw(model)
        return {"access": tabs.draw_access, "networks": tabs.draw_networks,
                "overview": tabs.draw_overview}[key](model)

    return [(key, name, model, draw(key, model, every)) for key, name, model, every in models]


def diagram(inventory, graph, written) -> dict[str, str]:
    """The files for generated/. `written` is what overrides.yml says."""
    models = _models(inventory, graph, written)
    font = svg.font_face()
    main = condense(build(inventory, shown(graph), written.get("overview", [])), every=False)
    return {
        "diagram.svg": svg.draw(main, layout(main, every=False), font=font),
        "diagram.html": html.document(_drawn(models), font),
    }


def load_graph(docs: Path):
    """The inventory, its links and the overview list, from a checkout."""
    inventory = store.load(docs / "generated/inventory.json")
    config = yaml.safe_load((docs / "inventory/config.yml").read_text(encoding="utf-8")) or {}
    written, _ = overrides.load(
        docs / "inventory/overrides.yml",
        config.get("public_names"),
        config.get("private_ranges") or [],
    )
    graph = link(inventory["records"], written, (config.get("public_names") or {}).values())
    return inventory, graph, written


def _proxied(routes) -> bool:
    """Whether Cloudflare's proxy is in front of anything that has a web route."""
    web = {r["name"] for r in routes if r["kind"] in ("ingress", "tunnel")}
    # A name with a record of its own is not answered by a wildcard.
    by_wildcard = web - {r["name"] for r in routes if r["kind"] == "dns"}
    return any(
        r["kind"] == "dns"
        and r.get("via") == "proxied"
        and (r["name"] in web
             or r["name"].startswith("*.") and any(n.endswith(r["name"][1:]) for n in by_wildcard))
        for r in routes
    )  # fmt: skip


def _counts(inventory, graph, written, keep, font):
    """The counts copy: (page, problems). Machines are renamed; apps are only counted."""
    rules = redact.rules(inventory, graph, keep, ("machine-names",), publish.SERVER)
    models = []
    tabs_ = _models(inventory, graph, written, rules)
    totals = tabs_[0][2].totals  # the Summary counts for the other tabs too
    proxied = _proxied(inventory["records"].get("route", []))
    for key, name, tab, every in tabs_:
        if key in publish.TABS:
            tab.totals = totals
            redact.apply(tab, rules)
            redact.counts(tab, key)
            models.append((key, name, publish.publish(key, tab, proxied), every))
    drawn = _drawn(models)
    text = "\n".join(
        "\n".join([redact.html_text(d), redact.model_text(m, images=False)])
        for _, _, m, d in drawn
    )
    # What stays named is the plumbing that a card of its own is drawn for.
    allowed = {i.label.casefold() for _, _, m, _ in drawn for i in m.walk()}
    named = {c["name"] for c in inventory["records"]["container"]}
    found = [f"share-counts.html: {n}" for n in sorted(named)
             if n.casefold() not in allowed
             and re.search(rf"(?<![A-Za-z0-9]){re.escape(n.casefold())}(?![A-Za-z0-9])",
                           text.casefold())]  # fmt: skip
    both = {"share-counts.html": text}
    found += redact.leaks(both, inventory, rules, both)
    left = publish.not_aliases([m for _, _, m, _ in models], rules.machines)
    found += [f"share-counts.html: {label} is not an alias" for label in left]
    publish.number([m for _, _, m, _ in models], rules.machines.values())
    return html.document(_drawn(models), font, headings=publish.HEADINGS), found


def share(docs: Path, out: Path, keep=(), hide=(), committed=False, warnings=None) -> list[str]:
    """Write share copies to `out`. Returns problems; if there are any, nothing is written.

    `committed` is for `render`, which keeps the default share.html in generated/share/.
    A person running `share` by hand, perhaps with `--keep`, may not write into generated/.
    """
    generated = (docs / "generated").resolve()
    if not committed and (out.resolve() == generated or generated in out.resolve().parents):
        return ["share: --out must not be inside generated/"]
    if not (docs / "generated/inventory.json").exists():
        return ["share: there is no inventory: run collect first"]
    try:
        inventory, graph, written = load_graph(docs)
    except (overrides.OverrideError, yaml.YAMLError) as error:
        return [str(error)]  # never share with a `hide` list that could not be read
    # As in `render`, a source that is down may be why a name is missing. Not for
    # `hide`, though: an entry that matches nothing hides nothing.
    down = any(s["status"] != "ok" for s in inventory["sources"].values())
    errors = [e for e in graph.errors if not down or e.startswith("hide:")]
    if errors:
        return errors
    rules = redact.rules(inventory, graph, keep, hide)
    models = _models(inventory, graph, written, rules)
    # share.svg and share.png are the overview with every app listed, which no tab draws.
    model = condense(build(inventory, shown(graph), written.get("overview", [])), every=True)
    for _, _, tab, _ in models:
        redact.apply(tab, rules)
    redact.apply(model, rules)
    drawn = _drawn(models)
    big = layout(model, every=True)
    by_key = {key: (m, drawing) for key, _, m, drawing in drawn}
    every_svg = svg.draw(model, big, every=True, slug="every")

    def page_text(images):
        return "\n".join(
            "\n".join([redact.html_text(d), redact.model_text(m, images=images)])
            for k, (m, d) in by_key.items()
        )

    checked = {"share.svg": redact.svg_text(every_svg), "share.html": page_text(True)}
    # Image tags can look like addresses, so the search by shape leaves images out.
    free = {"share.svg": checked["share.svg"], "share.html": page_text(False)}
    found = redact.leaks(checked, inventory, rules, free)
    if found:
        return [f"share: not written, {len(found)} removed value(s) are still there", *found]
    font = svg.font_face()
    counted = ""
    if committed:
        counted, found = _counts(inventory, graph, written, keep, font)
        if found:
            return [f"share: counts copy not written, {len(found)} name(s) still there", *found]
    out.mkdir(parents=True, exist_ok=True)
    (out / "share.html").write_text(html.document(drawn, font), encoding="utf-8")
    if committed:
        (out / "share-counts.html").write_text(counted, encoding="utf-8")
        for old in out.glob("share-counts-*.png"):  # never beside a page they do not show
            old.unlink()
        # The SVG and PNG made below use the old drawing style, so the committed copy is the
        # pages and screenshots of some of their tabs. With no browser, old share-*.png stay.
        try:
            for page, prefix, shown_tabs in (("share", "share-", ["summary", "every"]),
                                       ("share-counts", "share-counts-", list(publish.TABS))):
                node({"cmd": "shot", "html": str((out / f"{page}.html").resolve()),
                      "out": str(out.resolve()), "tabs": shown_tabs, "prefix": prefix,
                      "still": page == "share-counts"})  # fmt: skip
        except NodeError as error:
            if warnings is None:
                return [f"share: pictures not written: {error}"]
            warnings.append(f"share: pictures not written: {error}")
        return []
    still = svg.draw(model, big, every=True, moving=False)
    png = node({"cmd": "png", "svg": still, "width": round(min(big.width * 2, 6000))})
    drawing = svg.draw(model, big, every=True, font=font)
    (out / "share.svg").write_text(drawing, encoding="utf-8")
    (out / "share.png").write_bytes(png)
    return []
