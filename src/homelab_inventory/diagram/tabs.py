# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""The Overview, Networks and Access tabs, drawn like the Every app tab.

Only the front doors and the servers are boxes. The machines inside a server are plain
headings, and apps are plain text. Each tab is a `Model` that is redacted and then drawn from
the model alone: data sits in text, never in an attribute, and our own words are marked `fixed`.
The grey lines are listed in the markup (`t-ln`) and drawn by the page script at run time.
"""

from collections import defaultdict
from html import escape

from . import every, views
from .model import Edge, Model
from .summary import _Backups, _bare, _listed, on_host

NODES = ("visitors", "router", "cloudflare", "traefik", "crowdsec")
ALL_SERVERS = "o-box:all"  # a line from here starts at the row of servers, not at one


def _fixed(item) -> str:
    return " fixed" if item.fixed else ""


def _line(edge) -> str:
    """One line to draw. The kind (web, tunnel, forward or backup) is our own word."""
    return (f'<b class="t-ln fixed" data-from="{edge.source}" data-to="{edge.target}" '
            f'data-kind="{edge.tone}">{escape(edge.note)}</b>')


def _lines(model) -> str:
    return "".join(_line(e) for e in model.edges)


def _join(model, source, target, kind, note=""):
    ident = f"{source.id.split(':')[0]}:line{len(model.edges)}"
    if any(e.tone == kind and e.note == note for e in model.edges):
        note = ""  # said once is enough
    model.edges.append(Edge(ident, source.id, target.id, "backup" if kind == "backup" else "web",
                            note=note, tone=kind))


def _node(item, key="") -> str:
    about = f'<span class="fixed">{escape(item.about)}</span>' if item.about else ""
    note = f"<span>{escape(item.note)}</span>" if item.note else ""
    return (f'<button type="button" class="box e-node" data-id="{item.id}" data-node="{item.id}">'
            f'<b class="{_fixed(item).strip()}">{escape(item.label)}</b>{about}{note}</button>')


def _top(model, flat=False) -> str:
    """The front doors, as a block of boxes with room between them for the lines."""
    slots = "".join(
        f'<div class="t-slot t-{item.id.rpartition(":")[2]}">{_node(item)}</div>'
        for item in model.items if item.id.rpartition(":")[2] in NODES
    )
    return f'<div class="t-top{" t-flat" if flat else ""}">{slots}</div>'


def _flag(item) -> str:
    if item.tone not in ("warn", "bad") or not item.note:
        return ""
    word = "● Check: " if item.tone == "warn" else "▲ Exposed: "
    return (f'<p class="e-flag{" t-bad" if item.tone == "bad" else ""}">'
            f'<span class="fixed">{word}</span>{escape(item.note)}</p>')


def _sheet(key, body, hint) -> str:
    return (f'<div class="t-sheet" id="{key}-sheet">{body}'
            f'<p class="e-hint fixed">{escape(hint)}</p></div>')


def _rekey(model, ids) -> None:
    """Give boxes new ids everywhere they are named."""
    for item in model.walk():
        item.id = ids.get(item.id, item.id)
    for edge in model.edges:
        edge.source = ids.get(edge.source, edge.source)
        edge.target = ids.get(edge.target, edge.target)
    for entry in model.entries:
        entry["box"] = ids.get(entry["box"], entry["box"])
        entry["boxes"] = sorted({ids.get(b, b) for b in entry["boxes"]})


def _rename(model, prefix) -> None:
    """Give the boxes this tab's own ids, so no two tabs share one."""
    _rekey(model, {i.id: f"{prefix}-box:{i.id.partition(':')[2]}" for i in model.walk()})


# ---- Overview -------------------------------------------------------------------------


def overview(inventory, graph, written) -> Model:
    """The machines and what moves between them: the Every app tab without its apps."""
    model = every.every(inventory, graph, written)
    for server in [i for i in model.items if i.id.startswith("e-box:server")]:
        ways = set()
        for machine in server.children:
            for a in machine.children:
                ways |= {x.via for x in (a, *a.children) if x.via}
            published = sum(1 for a in machine.children if a.via
                            or any(k.via for k in a.children))
            if machine.fixed:  # machines without containers: a plain list of names
                names = [a.label for a in machine.children] + [n for n, _, _ in machine.apps]
                machine.apps = sorted(((n, "", True) for n in names), key=lambda a: a[0].casefold())
            else:
                machine.apps = []
                machine.caption = machine.caption + (f" · {published} published"
                                                     if published else "")
                machine.details = [d for d in machine.details
                                   if d[0] not in ("Addresses", "Network")
                                   and not d[0].endswith(" link")]
            machine.children = []
        server.via = " ".join(sorted(ways))
    live = {i.id for i in model.walk()}
    model.entries = [e for e in model.entries if e["box"] in live]
    for entry in model.entries:
        entry["boxes"] = [b for b in entry["boxes"] if b in live]
    _rename(model, "o")
    door = {k: i for k in NODES for i in model.items if i.id == f"o-box:{k}"}
    servers = [i for i in model.items if i.id.startswith("o-box:server")]
    backups = [i for i in model.items if i.id.startswith("o-box:backup")]
    j = lambda a, b, kind, note="": _join(model, a, b, kind, note)  # noqa: E731
    if "visitors" in door and "cloudflare" in door:
        j(door["visitors"], door["cloudflare"], "web", "public DNS")
    if "cloudflare" in door and "traefik" in door:
        j(door["cloudflare"], door["traefik"], "web", "https")
    if "router" in door and "traefik" in door:
        j(door["router"], door["traefik"], "forward", "port forward")
    if "traefik" in door and "crowdsec" in door:
        j(door["traefik"], door["crowdsec"], "web")
    for server in servers:
        if "traefik" in server.via.split() and "traefik" in door:
            j(door["traefik"], server, "web", "route")
        if "tunnel" in server.via.split() and "cloudflare" in door:
            j(door["cloudflare"], server, "tunnel:trunk", "tunnel")
    _backup_lines(model, inventory, graph, servers, backups, j)
    return model


def _backup_lines(model, inventory, graph, servers, backups, j) -> None:
    """A line from each server to the places where its machines are copied."""
    copies = _Backups(inventory["records"], graph)
    box_of = {}
    for storage, box in zip(copies.targets, backups, strict=False):
        box_of[storage] = box
    names = {s.id: {m.label.casefold() for m in s.children} for s in servers}
    found = set()
    for key, stores in copies.copies.items():
        name = graph.name(key).casefold()
        for server in servers:
            if name in names[server.id] or name == server.label.casefold():
                for store in stores:
                    if store in box_of and (server.id, store) not in found:
                        found.add((server.id, store))
                        j(server, box_of[store], "backup", "copies" if not found - {
                            (server.id, store)} else "")


def draw_overview(model) -> str:
    servers = [i for i in model.items if i.id.startswith("o-box:server")]
    backups = [i for i in model.items if i.id.startswith("o-box:backup")]
    boxes = ""
    for server in servers:
        solo = server.about == "separate server" and len(server.children) == 1
        inner = "".join(_machine(m, solo) for m in server.children)
        boxes += (f'<section class="e-server" data-node="{server.id}"><h2>{escape(server.label)}'
                  f'</h2><p class="fixed">{escape(every.under(server))}</p>'
                  f'<div class="t-grid">{inner}</div></section>')
    copies = "".join(
        f'<button type="button" class="box e-node e-copy" data-id="{b.id}" data-node="{b.id}">'
        f'<b{' class="fixed"' if b.fixed else ""}>{escape(b.label)}</b>'
        f"<span>{escape(b.note)}</span></button>" for b in backups)
    row = centre = ""
    if any(e.source == ALL_SERVERS for e in model.edges):  # a bracket under all of them
        row = f' data-node="{ALL_SERVERS}" style="position:relative;padding-bottom:26px"'
        centre = ' style="justify-content:center"'
        side = min(16, 50 // len(servers))  # as far as the middle of the outer servers
        boxes += (f'<div style="position:absolute;left:{side}%;right:{side}%;bottom:0;'
                  'height:18px;border:1px solid #8a8a8a;border-top:0"></div>')
    body = (_top(model) + f'<div class="t-servers"{row}>{boxes}</div>'
            f'<div class="t-backups"{centre}>{copies}</div>{_lines(model)}')
    return _sheet("overview", body, model.hint or
                  "Lines run from Traefik (solid) or the Cloudflare tunnel (dashed) to the servers "
                  "that publish apps, and from each server to where its machines are copied. "
                  "Choose a machine for what runs on it.")


def _machine(item, plain=False) -> str:
    head = "" if plain else (
        f'<b class="e-name box{_fixed(item)}" role="button" tabindex="0" data-id="{item.id}">'
        f"{escape(item.label)}</b> ")
    out = f'<div class="e-vm">{head}<small class="fixed">{escape(item.caption)}</small>'
    if item.tone == "warn" and item.note:
        out += ('<span class="e-flag"><span class="fixed">● Check: </span>'
                f"{escape(item.note)}</span>")
    elif item.fixed and item.note:
        out += f'<small class="fixed">{escape(item.note)}</small>'
    if item.apps:
        out += '<div class="e-fl">' + "".join(
            f'<span class="e-a" style="--c:{every.OTHER[1]}">{escape(n)}</span>'
            for n, _, _ in item.apps) + "</div>"
    return out + "</div>"


# ---- Networks -------------------------------------------------------------------------


def networks(inventory, graph, written=None) -> Model:
    purposes = (written or {}).get("purposes", {})
    groups = (written or {}).get("groups", [])
    model = views.networks(
        inventory, graph, lambda name, label: every.group(name, purposes, label, groups)[1]
    )
    front = next((i for i in model.items if i.focal), None)
    inside = {h.id: {h.id, *(c.id for c in h.children)} for h in model.items}
    reached = [h for h in model.items if h is not front
               and any(e.target in inside[h.id] for e in model.edges)]
    model.edges = []
    for item in model.walk():
        item.tone = ""
    for host in reached:
        _join(model, front, host, "web")
    return model


def draw_networks(model) -> str:
    front = next((i for i in model.items if i.focal), None)
    hosts = [i for i in model.items if i is not front]
    top = ""
    if front:
        top = (f'<div class="t-top t-flat t-one"><div class="t-slot t-traefik">{_node(front)}'
               "</div></div>")
    boxes = ""
    for host in hosts:
        heads = host.children or [host]
        inner = ""
        for net in heads:
            names = "".join(_app(a, tone) for a, tone in sorted(
                zip(net.apps, net.tones, strict=True),
                key=lambda p: p[0][0].removeprefix(views.MARK).casefold()))
            label = "" if net is host else (
                f'<b class="e-name box" role="button" tabindex="0" data-id="{net.id}">'
                f"{escape(net.label)}</b> "
                f'<small class="fixed">{every.counted(len(net.apps), "container")}</small>')
            inner += f'<div class="e-vm">{label}<div class="e-fl">{names}</div></div>'
        total = every.counted(host.count, "container")
        boxes += (f'<section class="e-server box" data-id="{host.id}" data-node="{host.id}">'
                  f"<h2>{escape(host.label)}</h2><p class=\"fixed\">Docker host · "
                  f'{total}</p><div class="t-grid">{inner}</div></section>')
    return _sheet("networks", top + f'<div class="t-servers t-nets">{boxes}</div>{_lines(model)}',
                  "Each heading is a Docker network. ● marks an app that Traefik publishes. "
                  "A line runs from Traefik to each host that has a published app or shares a "
                  "network with it.")


def _app(app, tone) -> str:
    name, _, up = app
    mark = name.startswith(views.MARK)
    shown = name.removeprefix(views.MARK)
    colour = tone if mark else "#8a8a8a"
    state = "" if up else " e-off"
    return (f'<span class="e-a t-ap{state}" style="--c:{colour}">{escape(shown)}</span>')


# ---- Access ---------------------------------------------------------------------------


def access(inventory, graph, written, share=None) -> Model:
    model = views.access(inventory, graph, share)
    model.edges = []
    own, meant = written.get("own_login", []), written.get("public", [])
    top = {i.about: i for i in model.items}
    nodes = {"visitors": top.get("the public internet"), "cloudflare": top.get("DNS and proxy"),
             "traefik": next((i for i in model.items if i.focal), None)}
    levels = [i for i in model.items if i not in nodes.values()]
    for item in nodes.values():
        if item:
            item.tone = ""
    _rekey(model, {item.id: f"a-box:{key}" for key, item in nodes.items() if item})
    for level in levels:
        level.tone = ""
        for kid in level.children:
            purposes = written.get("purposes", {})
            full = on_host(kid.label, graph.traefik_host)
            groups = written.get("groups", [])
            kid.group, kid.tone = every.group(_bare(kid.label), purposes, full, groups)
            kid.details.insert(0, ("Used for", kid.group))
    j = lambda a, b, kind, note="": _join(model, a, b, kind, note)  # noqa: E731
    v, c, t = (nodes[k] for k in ("visitors", "cloudflare", "traefik"))
    if v and c:
        j(v, c, "web", "public DNS")
    if c and t:
        j(c, t, "web", "https")
    for level in levels:
        if level.label == views.DIRECT and v:
            _join(model, v, level, "web:side", "skips the front door")
        elif level.label == views.LAN and t:
            _join(model, t, level, "forward", "")
        elif t:
            _join(model, t, level, "web", "")
        if level.label == views.OPEN:
            unchecked = [a for a, _, _ in level.apps if not _listed(a, own)
                         and not _listed(a, meant)]
            if unchecked:
                level.tone = "warn"
                level.note = (f"{len(unchecked)} {'has' if len(unchecked) == 1 else 'have'} "
                              "no sign-in recorded")
        if level.label == views.DIRECT and level.apps:
            level.tone, level.note = "bad", f"{len(level.apps)} skip the front door"
    return model


def draw_access(model) -> str:
    nodes = [i for i in model.items if i.id.rpartition(":")[2] in NODES]
    levels = [i for i in model.items if i not in nodes]
    boxes = ""
    for level in levels:
        by = defaultdict(list)
        for kid in level.children:
            by[kid.group].append(kid)
        body = ""
        for name, _ in every.ordered(by):
            if name in by:
                fixed = " fixed" if name in every.OURS else ""
                body += (f'<div class="e-cat"><div class="e-ch{fixed}">{escape(name)}</div>'
                         + "".join(_pub(k) for k in by[name]) + "</div>")
        total = level.count or len(level.children)
        apps = f"{total} app{'s' if total != 1 else ''}"
        boxes += (f'<section class="e-server" data-node="{level.id}">'
                  f'<h2 class="{_fixed(level).strip()}">{escape(level.label)}</h2>'
                  f'<p class="fixed">{escape(level.about)} · {apps}</p>'
                  f'{_flag(level)}<div class="t-cat">{body}</div></section>')
    head = _top(model, flat=True) if nodes else ""
    return _sheet("access", head + f'<div class="t-servers t-wrap">{boxes}</div>{_lines(model)}',
                  "Boxes are what stands in front of an app. Choose an app for its web "
                  "addresses. Amber and red mark a place that needs a look.")


def _pub(item) -> str:
    colour = item.tone or every.OTHER[1]
    return (f'<div class="e-p"><span class="e-a e-pub box" role="button" tabindex="0" '
            f'data-id="{item.id}" style="--c:{colour}">{escape(item.label)}</span></div>')


STYLE = """
.t-sheet{position:relative;padding:0 8px;font-size:14px;line-height:1.45}
.t-top{display:grid;grid-template-columns:repeat(6,1fr);grid-template-rows:auto 40px auto 70px auto;
  margin:22px 0 0}
.t-slot{display:flex;justify-content:center}.t-slot .e-node{width:200px}
.t-visitors{grid-column:3/5;grid-row:1}.t-router{grid-column:2;grid-row:5}
.t-cloudflare{grid-column:3/5;grid-row:3}.t-traefik{grid-column:3/5;grid-row:5}
.t-crowdsec{grid-column:5;grid-row:5}.t-one{grid-template-rows:auto}.t-one .t-traefik{grid-row:1}
.t-servers{display:flex;gap:56px;align-items:stretch;margin-top:90px}
.t-servers>.e-server{flex:1;min-width:0}
.t-wrap{flex-wrap:wrap}.t-wrap>.e-server{flex:1 1 300px}
.t-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;
  align-items:start}
.t-backups{display:flex;gap:20px;margin-top:90px}
/* Server boxes take the Summary's colours in turn: a bar on top and a tint. */
.e-server{border-top:4px solid var(--hue,#7d8ca3);background:var(--tint,#3d3f42)}
.e-servers>.e-server:nth-child(4n+1),.t-servers>.e-server:nth-child(4n+1){--hue:#8f76c4;--tint:#403d47}
.e-servers>.e-server:nth-child(4n+2),.t-servers>.e-server:nth-child(4n+2){--hue:#2f9a94;--tint:#334140}
.e-servers>.e-server:nth-child(4n+3),.t-servers>.e-server:nth-child(4n+3){--hue:#7d8ca3;--tint:#3d3f42}
.e-servers>.e-server:nth-child(4n+4),.t-servers>.e-server:nth-child(4n+4){--hue:#4f86c6;--tint:#383f47}
.t-ln{display:none}
.t-nets{flex-wrap:wrap}.t-nets>.e-server{flex:1 1 240px}
.t-nets>.e-server:first-child{flex:2 1 560px}
.t-sheet .e-node,.t-sheet .e-server{position:relative;z-index:1}
.t-sheet .e-a{overflow-wrap:anywhere}
.e-name.box{cursor:pointer}.e-name.box:hover{color:#fff}
.e-flag.t-bad,p.e-flag.t-bad{color:#ef6b64;border-color:#ef6b64}
p.e-flag{display:block;margin:6px 0 10px}
.t-ap.e-off{color:#b0b0b0}
.t-cat{display:flex;flex-direction:column;gap:6px}
.t-cat .e-cat:before,.t-cat .e-cat:after{display:none}
.t-cat .e-ch{padding-left:0}
.t-sheet svg.e-lines{position:absolute;left:0;top:0;pointer-events:none;overflow:visible;
  z-index:0}
body.t nav [data-zoom],body.t nav label{display:none}
body.t h1{font-family:inherit;font-weight:600;font-size:30px}
"""
