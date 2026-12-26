# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""The Every app tab: servers as boxes, every app on its machine, grouped by what it is for.

Like the Summary, the markup is drawn from a `Model` only, so redaction sees everything it
shows. Data goes in the fields `redact` cleans (`label`, `note`, `apps`, `details`); our own
words are marked `fixed`. The lines between boxes are drawn by the page script, at run time.
"""

import re
from collections import defaultdict
from html import escape

from . import views
from .model import GROUPS as SUMMARY_GROUPS
from .model import HOMELAB, Item, Model, build, capital
from .summary import _and, _Backups, _listed, _when, custom_group, said_purpose

# (name, colour, words in the app's name). The first group that matches wins, in this order.
GROUPS = (
    ("Documents, notes and links", "#4f86c6",
     r"bookstack|paperless|wikijs|hedgedoc|trilium"),
    ("Files and photos", "#2f9a94", r"nextcloud|immich|syncthing|filebrowser|seafile"),
    ("Sign-in and security", "#a8699c",
     r"authentik|authelia|bitwarden|vaultwarden|crowdsec|wazuh|fail2ban"),
    ("Data and backups", "#b08968",
     r"db$|[-_]db|redis|postgres|mariadb|backup|restic|duplicati|kopia|borg"),
    ("Home and tools", "#7fa05a", r"homeassistant|homepage|esphome|ntfy"),
    ("Build and CI", "#5fb3d4", r"jenkins|github-runner|runner"),
    ("Monitoring and alerts", "#d2c4a0",
     r"uptime|prometheus|netdata|grafana"),
    ("Network and management", "#8f9fb8",
     r"traefik|pihole|unbound|nebula|^ntp|haproxy|ddns|dockhand|socket-proxy|portainer"
     r"|cloudflare"),
)
OTHER = ("Other", "#7d8ca3")
# The first match wins, so the narrower words come first.
ORDER = (5, 3, 0, 1, 2, 6, 7, 4)


# Every group name that is our own word. Any other came from overrides.yml.
OURS = {g[0] for g in GROUPS} | set(SUMMARY_GROUPS)
# Summary tab groups that are not groups here keep a colour when `purposes:` names one.
COLOURS = {
    "Home and everyday tools": "#7fa05a",
    "Sign-in and passwords": "#a8699c",
    "Security": "#a8699c",
    "Running the homelab": "#8f9fb8",
    **{g[0]: g[1] for g in GROUPS},
}


def group(name: str, purposes=None, label="", groups=()) -> tuple[str, str]:
    """(group, colour). `purposes:` wins, matched on `label` as the Summary tab does,
    then the owner's `groups:`, then our words. A `colour` there replaces ours."""
    said = said_purpose(label or name, purposes or {}) or custom_group((name,), groups)
    if not said:
        said = next((GROUPS[n][0] for n in ORDER
                     if re.search(GROUPS[n][2], name, re.IGNORECASE)), OTHER[0])  # fmt: skip
    theirs = {g["name"]: g["colour"] for g in groups if "colour" in g}
    return said, theirs.get(said, COLOURS.get(said, OTHER[1]))


def ordered(names) -> list[tuple[str, str]]:
    """(group, colour) for our groups and any other in `names`, in the order they are shown."""
    base = [g[0] for g in GROUPS]
    extra = set(names) - set(base) - {OTHER[0]}
    extra = sorted(extra, key=lambda n: (n not in SUMMARY_GROUPS, SUMMARY_GROUPS.index(n)
                                         if n in SUMMARY_GROUPS else 0, n.casefold()))  # fmt: skip
    return [(n, COLOURS.get(n, OTHER[1])) for n in (*base, *extra, OTHER[0])]


def _depends(record) -> list[str]:
    text = record["labels"].get("com.docker.compose.depends_on", "")
    return [part.split(":")[0] for part in text.split(",") if part]


def _parents(records, published) -> dict[str, str]:
    """container name -> the app it belongs to, on one host.

    A name that continues another's (Wiki-db) belongs to it. Otherwise a compose
    `depends_on` joins them, and the one that is not public is the helper.
    """
    names = {c["name"] for c in records}
    out = {}
    for name in sorted(names, key=len, reverse=True):
        longer = [n for n in names if n != name and name.casefold().startswith(n.casefold())
                  and name[len(n)] in "-_" + name[len(n):][:1].upper()]
        base = max(longer, key=len, default=None)
        if base and len(base) >= 3:
            out[name] = base
    service = {(c["labels"].get("com.docker.compose.project"),
                c["labels"].get("com.docker.compose.service")): c["name"] for c in records}
    for c in records:
        project = c["labels"].get("com.docker.compose.project")
        for needed in (service.get((project, d)) for d in _depends(c)):
            if not needed or needed == c["name"]:
                continue
            one, other = c["name"], needed
            if ((one in published) != (other in published)) and (one in published):
                child, parent = other, one
            elif (one in published) != (other in published):
                child, parent = one, other
            else:
                child, parent = (other, one) if re.search(r"db|redis|unbound", other, re.I) \
                    else (one, other)
            out.setdefault(child, parent)
    # An app's helpers sit directly under it, and nothing is its own ancestor.
    flat = {}
    for name in out:
        seen, here = {name}, out[name]
        while here in out and out[here] not in seen:
            seen.add(here)
            here = out[here]
        if here != name and here in names and here not in flat.get(name, ()):
            flat[name] = here
    return flat


def counted(n: int, word: str) -> str:
    return f"{n} {word}{'s' if n != 1 else ''}"


def under(server) -> str:
    """The words under a server's name. `about` is not said twice."""
    said = [server.about] if server.about != server.caption else []
    return " · ".join([*said, server.caption])


def every(inventory, graph, written, share=None) -> Model:
    """`graph` is as drawn (`shown`). `share` is not needed: redaction runs on the model."""
    g, records = graph, inventory["records"]
    main = build(inventory, g, written.get("overview", []))
    out = Model([], [], [], headings=())
    count = 0

    def add(parent, label, **values):
        nonlocal count
        item = Item(f"e-box:{count}", label, HOMELAB, **values)
        count += 1
        (parent.children if parent else out.items).append(item)
        return item

    # How each hostname comes in, and how it is guarded.
    levels = defaultdict(set)
    for r in records["route"]:
        if r["source"] == "traefik":
            levels[r["name"]].add(views._login(r, g.auth_middlewares))
    pub = defaultdict(lambda: {"via": "", "names": set()})
    for x in g.links:
        if x["kind"] == "serves" and x["from"].startswith("name:"):
            end = pub[x["to"]]
            end["names"].add(g.name(x["from"]))
            end["via"] = "tunnel" if x["label"] != "traefik" or end["via"] == "tunnel" \
                else "traefik"
    own, meant = written.get("own_login", []), written.get("public", [])
    purposes, groups = written.get("purposes", {}), written.get("groups", [])
    hosts = {}  # container key -> "name (Host)", which `purposes:` may use

    def sign_in(label, names) -> str:
        found = set().union(*(levels.get(n, {views.OPEN}) for n in names))
        if found == {views.LOGIN}:
            return "A sign-in page at the front door"
        if _listed(label, own):
            return "The app's own login"
        if _listed(label, meant):
            return "Open on purpose, read-only"
        if found == {views.ALLOW}:
            return "Limited to approved addresses"
        return "None recorded at the front door"

    containers = views._View(inventory, g, "e").containers()
    for key, c in containers.items():
        hosts[key] = f"{c['name']} ({capital(c['host'])})"
    by_host = defaultdict(list)
    for key, c in containers.items():
        by_host[c["host"].casefold()].append((key, c))
    machine_key = {}  # machine name (folded) -> link ends that name it
    for key in pub:
        if not key.startswith("container:"):
            machine_key.setdefault(g.name(g.of(key)).casefold(), []).append(key)

    def app(parent, label, key, kids, host, said):
        info = pub.get(key)
        name, colour = group(said or label, purposes, hosts.get(key, ""), groups)
        item = add(parent, label, group=name, via=info["via"] if info else "")
        item.fixed = said != ""
        item.tone = colour
        item.apps = []
        item.details = [("Used for", name), ("Runs on", host)]
        if info:
            item.details += [("Web address", n) for n in sorted(info["names"],
                                                                key=lambda n: (len(n), n))]
            item.details.append(("Comes in through",
                                 "Cloudflare tunnel" if info["via"] == "tunnel" else "Traefik"))
            item.details.append(("Sign-in", sign_in(label, info["names"])))
        out.entries.append({"label": label, "box": item.id, "boxes": [item.id], "edges": []})
        for n in sorted(info["names"] if info else ()):
            out.entries.append({"label": n, "box": item.id, "boxes": [item.id], "edges": []})
        for kid in kids:
            item.details.append(("Runs with", kid))
        return item

    def machine(server, guest):
        rows = by_host.get(guest.label.casefold(), [])
        item = add(server, guest.label)
        item.caption = counted(len(rows), "container")
        item.dim = guest.dim
        item.details = list(guest.details)
        published = {c["name"] for k, c in rows if k in pub}
        parents = _parents([c for _, c in rows], published)
        record = {c["name"]: (k, c) for k, c in rows}
        kids = defaultdict(list)
        for child, parent in parents.items():
            kids[parent].append(child)
        found = {n: group(n, purposes, hosts.get(record[n][0], ""), groups)[0] for n in record}
        rank = [name for name, _ in ordered(found.values())]
        for name in sorted(record, key=lambda n: (rank.index(found[n]), n.casefold())):
            if name in parents:
                continue
            key = record[name][0]
            head = app(item, name, key, sorted(kids[name], key=str.casefold), guest.label, "")
            head.apps = [(k, record[k][1]["image"], record[k][1]["state"] == "running")
                         for k in sorted(kids[name], key=str.casefold)]
            for k in sorted(kids[name], key=str.casefold):
                sub = app(head, k, record[k][0], [], guest.label, "")
                sub.details = [d for d in sub.details if d[0] != "Runs with"]
        for key in machine_key.get(guest.label.casefold(), []) if rows else []:
            app(item, "The server itself", key, [], guest.label, guest.label).fixed = True
        return item

    nodes = {"visitors": ("Visitors", "the public internet", True),
             "cloudflare": ("Cloudflare", "public DNS", True)}
    for key, (label, about, fixed) in nodes.items():
        add(None, label, fixed=fixed, about=about).id = f"e-box:{key}"
    for key, role in (("traefik", "traefik"), ("crowdsec", "crowdsec")):
        for x in main.items:
            if x.role == role:
                node = add(None, x.label, about=x.about, note=x.note, details=list(x.details))
                node.id = f"e-box:{key}"
    for x in main.items:
        if x.about == "network device":
            node = add(None, x.label, about=x.about, details=list(x.details))
            node.id = "e-box:router"
            break

    for top in main.items:
        loose = top.about != "Proxmox node"
        if loose and not (by_host.get(top.label.casefold())):
            continue
        server = add(None, top.label, about="separate server" if loose else "home server")
        server.id = f"e-box:server{len(out.items)}"
        guests = top.children if not loose else [top]
        # A guest whose node is not drawn is on its own too, but it is still virtual.
        # Outside Proxmox we cannot tell whether a machine is physical.
        unknown = loose and top.about != "virtual guest"
        server.caption = server.about if unknown else counted(len(guests), "virtual machine")
        plain, withs = [], []
        for guest in guests:
            (withs if by_host.get(guest.label.casefold()) else plain).append(guest)
        withs.sort(key=lambda gu: -len(by_host[gu.label.casefold()]))
        for guest in withs:
            machine(server, guest)
        if plain and not loose:
            rest = add(server, "Machines without containers", fixed=True)
            rest.caption = counted(len(plain), "virtual machine")
            off = [p.label for p in plain if p.dim]
            rest.note = f"off: {_and(off)}" if off else ""
            for p in plain:
                keys = machine_key.get(p.label.casefold())
                if keys:
                    app(rest, p.label, keys[0], [], p.label, "")
                else:
                    rest.apps.append((p.label, "", not p.dim))
        server.details = [("Virtual machines", ", ".join(gu.label for gu in guests))]

    copies = _Backups(records, g)
    left, machines = copies.left_out(), len(copies.guests)
    for storage in copies.targets:
        has = sum(storage in v for v in copies.copies.values())
        times = sorted({_when(j["schedule"]) for j in copies.jobs
                        if f"storage:{j['storage']}" == storage})
        place = copies.place(storage)
        out_of = [n for n, kept in left if place not in kept]
        note = f"{has} of {machines} machines, {_and(times)}"
        if out_of:
            note += f" · {_and(out_of)} left out"
        box = add(None, place, note=note, about="copies kept here")
        box.id = f"e-box:backup{len(out.items)}"
        box.details = [("Copy", note)]
        if out_of:
            box.tone = "warn"
    # The machines that have one copy only carry the flag.
    flagged = {name: kept for name, kept in left}
    for item in out.walk():
        if item.id.startswith("e-box:") and item.caption and item.label in flagged:
            item.tone = "warn"
            item.note = f"Only backed up to {_and(flagged[item.label])}"
    return out


def _dot(item) -> str:
    return f'<span class="e-a" style="--c:{item.tone or OTHER[1]}">{escape(item.label)}</span>'


def _row(item, kid=False) -> str:
    colour = item.tone or OTHER[1]
    cls = "e-a" + (" box e-pub" if item.via else "")
    attrs = f' data-id="{item.id}" role="button" tabindex="0"' if item.via else ""
    fixed = " fixed" if item.fixed else ""
    name = f'<span class="{cls}{fixed}" style="--c:{colour}"{attrs}>{escape(item.label)}</span>'
    return f'<div class="e-p{" e-k" if kid else ""}">{name}</div>'


def _family(head) -> str:
    published = [k for k in head.children if k.via]
    quiet = [k for k in head.children if not k.via]
    out = '<div class="e-g">' + _row(head) + "".join(_row(k, True) for k in published)
    if quiet:
        out += '<div class="e-fl e-k">' + "".join(_dot(k) for k in quiet) + "</div>"
    return out + "</div>"


def _machine(item, plain=False) -> str:
    heads = item.children
    live = [h for h in heads if h.via or any(k.via for k in h.children)]
    quiet = [h for h in heads if h not in live]
    out = f'<div class="e-vm{" e-wide" if len(heads) > 12 else ""}">'
    fixed = " fixed" if item.fixed else ""
    if not plain:
        out += f'<b class="e-name{fixed}">{escape(item.label)}</b> '
    out += f'<small class="fixed">{escape(item.caption)}</small>'
    if item.tone == "warn" and item.note:
        out += ('<span class="e-flag"><span class="fixed">● Check: </span>'
                f"{escape(item.note)}</span>")
    elif item.fixed and item.note:
        out += f'<small class="fixed">{escape(item.note)}</small>'
    if live:
        out += '<h4 class="fixed">Published by name</h4>'
        for via, label in (("traefik", "Traefik"), ("tunnel", "Cloudflare tunnel")):
            mine = [h for h in live if (h.via or next(k.via for k in h.children if k.via)) == via]
            if not mine:
                continue
            out += (f'<div class="e-rail e-{via}"><span class="e-pill fixed" data-via="{via}">'
                    f'{label}</span><div class="e-cats">')
            for name, _ in ordered(h.group for h in mine):
                inside = [h for h in mine if h.group == name]
                if inside:
                    fixed = " fixed" if name in OURS else ""
                    out += (f'<div class="e-cat"><div class="e-ch{fixed}">{escape(name)}</div>'
                            + "".join(_family(h) for h in inside) + "</div>")
            out += "</div></div>"
    if quiet or item.apps:
        out += '<h4 class="e-q fixed">Not published</h4>'
        for head in quiet:
            if head.children:
                out += _family(head)
        flat = [h for h in quiet if not h.children]
        out += ('<div class="e-fl">' + "".join(_dot(h) for h in flat)
                + "".join(f'<span class="e-a" style="--c:{OTHER[1]}">{escape(n)}</span>'
                          for n, _, _ in item.apps) + "</div>")
    return out + "</div>"


def _node(item, key) -> str:
    about = f'<span class="fixed">{escape(item.about)}</span>' if item.about else ""
    note = f"<span>{escape(item.note)}</span>" if item.note else ""
    label = f'<b class="{"fixed" if item.fixed else ""}">{escape(item.label)}</b>'
    return (f'<button type="button" class="box e-node" data-id="{item.id}" data-node="{key}">'
            f"{label}{about}{note}</button>")


def draw(model) -> str:
    """The tab's markup. The page script draws the lines and fills the side panel."""
    nodes = {i.id.removeprefix("e-box:"): i for i in model.items
             if i.id.removeprefix("e-box:") in ("visitors", "cloudflare", "router", "traefik",
                                                "crowdsec")}
    servers = [i for i in model.items if i.id.startswith("e-box:server")]
    backups = [i for i in model.items if i.id.startswith("e-box:backup")]
    top = "".join(f'<div class="e-slot e-{k}">{_node(nodes[k], k)}</div>'
                  for k in ("visitors", "router", "cloudflare", "traefik", "crowdsec")
                  if k in nodes)
    used = {i.group: i.tone for i in model.walk() if i.group}
    legend = "".join(
        f'<u{' class="fixed"' if n in OURS else ""} style="--c:{c}">{escape(n)}</u>'
        for n, c in ((n, used.get(n, c)) for n, c in ordered(used)) if n != OTHER[0]
    )
    boxes = ""
    for server in servers:
        solo = server.about == "separate server" and len(server.children) == 1
        inner = "".join(_machine(m, solo) for m in server.children)
        boxes += (f'<section class="e-server"><h2>{escape(server.label)}</h2>'
                  f'<p class="fixed">{escape(under(server))}</p>'
                  f'<div class="e-grid">{inner}</div></section>')
    copies = "".join(
        f'<button type="button" class="box e-node e-copy" data-id="{b.id}">'
        f'<b>{escape(b.label)}</b><span>{escape(b.note)}</span></button>' for b in backups)
    return (
        '<div class="e-sheet" id="e-sheet">'
        f'<div class="e-legend">{legend}</div>'
        f'<div class="e-top" id="e-top">{top}</div>'
        f'<div class="e-servers" id="e-servers">{boxes}</div>'
        f'<div class="e-backups" id="e-backups">{copies}</div>'
        '<p class="e-hint fixed">Lines run from Traefik (solid) or the Cloudflare tunnel '
        "(dashed) into each group of apps they publish. Choose an app with a dotted underline "
        "for its web addresses. Indented containers belong to the app above them.</p></div>"
    )


STYLE = """
body.every nav [data-zoom],body.every nav label{display:none}
body.every h1{font-family:inherit;font-weight:600;font-size:30px}
.e-sheet{position:relative;padding:0 8px 0 72px;font-size:14px;line-height:1.45}
.e-legend u{text-decoration:none;margin-right:18px;font-size:13px;color:#B8B8B8}
.e-legend u:before{content:"";display:inline-block;width:12px;height:12px;border-radius:3px;
  background:var(--c);margin-right:6px}
.e-top{display:grid;grid-template-columns:repeat(6,1fr);grid-template-rows:auto 36px auto 64px auto;
  margin:22px 0 0}
.e-slot{display:flex;justify-content:center}.e-slot .e-node{width:200px}
.e-visitors{grid-column:3/5;grid-row:1}.e-router{grid-column:1/3;grid-row:3}
.e-cloudflare{grid-column:3/5;grid-row:3}.e-traefik{grid-column:2/4;grid-row:5}
.e-crowdsec{grid-column:5/7;grid-row:5}
.e-node{display:flex;flex-direction:column;gap:2px;text-align:center;background:#383f47;
  color:#EDEDED;border:1px solid #555;border-top:4px solid #4f86c6;border-radius:12px;
  padding:10px 12px;font:inherit}
.e-node b{font-size:16px}.e-node span{color:#B8B8B8;font-size:12px}
.e-servers{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:64px;
  align-items:stretch}
.e-server{background:#333;border:1px solid #555;border-radius:14px;padding:16px;min-width:0}
.e-server h2{margin:0;font-size:21px}.e-server>p{margin:0 0 12px;color:#B8B8B8}
.e-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px;align-items:start}
.e-vm{border-top:1px solid #555;padding-top:10px;min-width:0}.e-wide{grid-column:1/-1}
.e-vm>b{font-size:16px}.e-vm small{color:#B8B8B8;font-size:12px;margin-left:6px}
.e-vm h4{margin:8px 0 4px;font-size:12px;font-weight:600;color:#B8B8B8}
.e-flag{display:inline-block;margin-left:8px;font-size:13px;color:#e0a83a;border:1px solid #e0a83a;
  background:#262626;border-radius:6px;padding:2px 8px}
.e-a{font-size:13px}.e-a:before{content:"";display:inline-block;width:8px;height:8px;
  border-radius:50%;background:var(--c);margin-right:5px}
.e-pub{cursor:pointer;border-bottom:1px dotted #7a7a7a}.e-pub:hover{color:#fff}
.e-fl{display:flex;flex-wrap:wrap;gap:3px 12px;color:#aaa}
.e-k{margin-left:13px;padding-left:8px;border-left:1px solid #666}.e-fl.e-k .e-a{font-size:12px}
.e-g{margin-bottom:4px;break-inside:avoid}.e-p{font-size:13px;line-height:1.6}
.e-rail{margin:8px 0 10px 8px;padding-left:22px;position:relative}
.e-rail:before{content:"";position:absolute;left:0;top:0;bottom:0;width:1.5px;background:#a6a6a6;
  opacity:.75}
.e-tunnel:before{background:repeating-linear-gradient(to bottom,#a6a6a6 0 7px,transparent 7px 12px)}
.e-pill{display:inline-block;font-size:11px;font-weight:600;letter-spacing:.06em;
  text-transform:uppercase;color:#d0d0d0;background:#383838;border:1px solid #a6a6a6;
  border-radius:12px;padding:2px 11px;margin:-4px 0 8px -12px;position:relative}
.e-cat{position:relative;break-inside:avoid;margin-bottom:10px}
.e-cat:before{content:"";position:absolute;left:-22px;top:9px;width:16px;
  border-top:1.5px solid #a6a6a6;opacity:.75}
.e-tunnel .e-cat:before{border-top-style:dashed}
.e-cat:after{content:"";position:absolute;left:-8px;top:4px;border:6px solid transparent;
  border-left:9px solid #a6a6a6;border-right:0}
.e-ch{padding-left:6px;font-size:11px;color:#a9b4c6;margin-bottom:2px}
.e-backups{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:20px;
  margin-top:64px}
.e-copy{align-items:flex-start;text-align:left;border-top-color:#a8699c;background:#433b42}
.e-hint{color:#B8B8B8;font-size:13px;margin:18px 0 0}
#views .e-sheet svg.e-lines{position:absolute;left:0;top:0;pointer-events:none;overflow:visible;
  height:100%;margin:0}
.e-lab{font:11px system-ui;fill:#a6a6a6}
.picked .e-sheet .box:not(.on){opacity:.35}
@media (prefers-reduced-motion:reduce),print{.e-dot{display:none}}
"""
