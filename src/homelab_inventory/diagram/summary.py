# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""The Summary tab: the homelab in five boxes, in plain language.

Data goes in the fields that `redact` cleans and checks (`note`, `sub`, `chips`, `details`).
Everything else here is our own wording, and is marked `fixed` in the markup.
"""

import re
from datetime import datetime
from html import escape

from . import views
from .model import GROUPS, HOMELAB, OTHER, Item, Model, capital, image_name

DOCS, FILES, HOME, SIGNIN, SECURITY, RUNNING = GROUPS[:-1]
# The first match wins, so the narrower words come first.
WORDS = (
    (SECURITY, "crowdsec fail2ban wazuh"),
    (SIGNIN, "authentik authelia bitwarden vaultwarden keycloak passbolt"),
    (DOCS, "bookstack paperless wikijs hedgedoc trilium"),
    (FILES, "nextcloud immich syncthing filebrowser seafile"),
    (RUNNING, "dockhand traefik uptimekuma pihole portainer grafana proxmox prometheus netdata "
              "jenkins"),  # fmt: skip
    (HOME, "homeassistant homepage ntfy esphome"),
)
DATABASES = re.compile(r"postgres|mariadb|mysql|redis|mongo|valkey|influxdb")
FILE_BACKUPS = re.compile(r"restic|duplicati|kopia|borg")
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
# Most exposed first: an app reached two ways is counted once, at the worst of them.
EXPOSURE = (views.DIRECT, views.OPEN, views.ALLOW, views.LOGIN)


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.casefold())


def _bare(label: str) -> str:
    """An app's name without the " (Host)" the Access view adds."""
    return re.sub(r" \([^()]*\)$", "", label)


def said_purpose(label: str, written: dict) -> str | None:
    """The group overrides.yml gives an app, by its label with or without " (Host)"."""
    said = {k.casefold(): v for k, v in written.items()}
    for name in (label, _bare(label)):
        if name.casefold() in said:
            return said[name.casefold()]
    return None


def on_host(label: str, host: str) -> str:
    """The label with " (Host)", so `purposes:` can name an app on the Traefik host too."""
    return label if label != _bare(label) or not host else f"{label} ({capital(host)})"


def _letters(text: str) -> str:
    """`_plain` that keeps letters of any script, for words the owner wrote."""
    return re.sub(r"[\W_]", "", text.casefold())


def custom_group(texts, groups) -> str | None:
    """The first of overrides.yml's `groups:` with a word in one of `texts`."""
    found = [_letters(t) for t in texts]
    for group in groups:
        if any(_letters(word) in text for word in group["words"] for text in found):
            return group["name"]
    return None


def purpose(label: str, image: str, written: dict, groups=()) -> str:
    said = said_purpose(label, written) or custom_group((_bare(label), image_name(image)), groups)
    if said:
        return said
    if _plain(_bare(label)) == "pbs":
        return RUNNING
    # The name first: an image such as "app" says less than what its owner called it.
    for text in (_plain(_bare(label)), _plain(image_name(image))):
        for group, words in WORDS:
            if any(word in text for word in words.split()):
                return group
    return OTHER


def _count(number: int, one: str, many: str) -> str:
    return f"{number} {one if number == 1 else many}"


def _and(names) -> str:
    names = list(names)
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def _when(schedule: str) -> str:
    """"tue,sat 01:15" in words. A dot, as ":15" looks like a port to the share copies."""
    days, _, time = schedule.rpartition(" ")
    time = time.replace(":", ".")
    if not days:
        return f"daily at {time}"
    names = days.split(",")
    if all(d in DAYS for d in names):
        days = ", ".join(d.title() for d in names)
    return f"{days} at {time}"


def _apps(inventory, graph, share):
    """label -> (level, image) for every app that can be reached from outside."""
    found = {}
    boxes = {box.label: box for box in views.access(inventory, graph, share).items}
    for level in EXPOSURE:
        for label, image, _ in boxes[level].apps if level in boxes else ():
            found.setdefault(label, (level, image))
    return found


def _collected(sources) -> str:
    """When the oldest source was read."""
    read = sorted(s["read"] for s in sources.values() if s.get("read"))
    if not read:
        return "at an unknown time"
    try:
        at = datetime.strptime(read[0], "%Y-%m-%d %H:%M UTC")
    except ValueError:
        return read[0]
    return f"{at.day} {at:%B %Y, %H:%M} UTC"


class _Backups:
    """What is scheduled to be copied, and where those copies sit."""

    def __init__(self, records, graph):
        g = graph
        guests = {g.of(f"guest:{r['vmid']}"): r for r in records["guest"]}
        self.guests = {k: v for k, v in guests.items() if k not in g.hidden}
        self.copies = {k: set() for k in self.guests}  # guest -> storage ids
        for x in g.links:
            if x["kind"] == "backs-up" and x["from"] in self.copies:
                self.copies[x["from"]].add(x["to"])
        self.on = {x["from"]: x["to"] for x in g.links if x["kind"] == "stored-on"}
        self.targets = sorted(set().union(*self.copies.values(), set()))
        self.jobs = [j for j in records["job"] if j["enabled"]]
        self.g = g

    def place(self, storage) -> str:
        """The machine a copy is kept on, or the storage's own name."""
        machine = self.on.get(storage)
        return self.g.name(machine) if machine else self.g.name(storage)

    def name(self, guest) -> str:
        return self.g.name(guest)

    def node(self, record) -> str:
        """The node a guest runs on, as drawn. Empty if it is hidden."""
        wanted = record["node"].casefold()
        for m in self.g.machines.values():
            if m.kind == "node" and m.name.casefold() == wanted:
                ident = self.g.canonical[m.id]
                if m.id in self.g.hidden or ident in self.g.hidden:
                    return ""
                return self.g.name(ident)
        return ""

    def missing(self):
        return sorted((self.name(k) for k, v in self.copies.items() if not v), key=str.casefold)

    def left_out(self):
        """(guest, the places that do have it) for each one a job excludes."""
        found = {}
        for job in self.jobs:
            storage = f"storage:{job['storage']}"
            for vmid in job["excluded"]:
                key = self.g.of(f"guest:{vmid}")
                has = self.copies.get(key)
                if has and storage not in has:
                    found[key] = (self.name(key), sorted(self.place(s) for s in has))
        return sorted(found.values())

    def same_hardware(self):
        """(storage machine, node) where the copies sit on the node they are copies of."""
        found = set()
        for storage in self.targets:
            machine = self.on.get(storage)
            record = self.guests.get(machine)
            node = self.node(record) if record else ""
            if node and any(
                storage in self.copies[k]
                for k, r in self.guests.items()
                if r["node"] == record["node"] and k != machine
            ):
                found.add((self.g.name(machine), node))
        return sorted(found)


def _listed(label: str, names) -> bool:
    said = {n.casefold() for n in names}
    return label.casefold() in said or _bare(label).casefold() in said


def summary(
    inventory, graph, purposes, share=None, own_login=(), public=(), groups=(),
    backup_places=(),
) -> Model:
    records, g = inventory["records"], graph
    model = Model([], [], [], headings=())

    def card(key, label, **values):
        item = Item(f"s-box:{key}", label, HOMELAB, fixed=True, **values)
        model.items.append(item)
        return item

    containers = [
        c for k, c in views._View(inventory, g, "s").containers().items()
        if g.canonical.get(f"docker:{c['host']}") not in g.hidden
    ]  # fmt: skip
    running = sum(c["state"] == "running" for c in containers)
    apps = _apps(inventory, g, share)
    at = {level: sorted((a for a, (x, _) in apps.items() if x == level), key=str.casefold)
          for level in EXPOSURE}  # fmt: skip
    total = len(apps)
    # Sign-ins inside an app, or a gate elsewhere: no API here can see them.
    own = sorted((a for a in apps if apps[a][0] != views.LOGIN and _listed(a, own_login)),
                 key=str.casefold)  # fmt: skip
    meant = sorted((a for a in apps if apps[a][0] != views.LOGIN and a not in own
                    and _listed(a, public)), key=str.casefold)  # fmt: skip
    unchecked = [a for a in at[views.OPEN] if a not in own and a not in meant]
    listed = bool(own_login or public)
    unsigned = (
        "with no sign-in recorded" if listed else "without a sign-in page at the front door"
    )

    people = card("people", "People", about="anyone on the internet",
                  caption="visit a public address")
    people.details.append(("Who", "Visitors on the internet. Devices at home are left out."))

    door = card("door", "Front door", figure=str(len(at[views.LOGIN])),
                caption="apps ask you to sign in here first")  # fmt: skip
    images = {image_name(c["image"]).casefold() for c in containers}
    parts = []
    if any(r["source"] == "cloudflare" for r in records["route"]):
        parts.append("Cloudflare")
        door.details.append(("Cloudflare", "answers for the public names"))
    if "traefik" in images:
        parts.append("Traefik")
        door.details.append(("Traefik", "passes each request to the right app"))
    if any("authentik" in c["image"] for c in containers):
        door.details.append(("Authentik", "is the sign-in page"))
    if "crowdsec" in images:
        parts.append("CrowdSec")
        door.details.append(
            ("CrowdSec", "runs here to block bad visitors. The collected data does not show "
                         "which apps it covers.")
        )  # fmt: skip
    door.about = " · ".join(parts)
    if own:
        inside = [a for a in own if a in at[views.OPEN]]
        if inside:
            door.details.append(("Sign in inside the app", ", ".join(inside)))
    shared = [a for a in meant if a in at[views.OPEN]]
    if shared:
        door.details.append(("Public, read-only", ", ".join(shared)))
    if listed and unchecked:
        door.details.append(("No sign-in recorded", ", ".join(unchecked)))
    if unchecked:
        here = "no sign-in recorded" if listed else "no sign-in page here"
        door.tone = "warn"
        door.note = f"{len(unchecked)} {'has' if len(unchecked) == 1 else 'have'} {here}"

    services = card("apps", "Services", about="what you can use", figure=str(total),
                    caption="apps reachable from outside")  # fmt: skip
    by_group = {}
    for label, (_, image) in apps.items():
        group = purpose(on_host(label, g.traefik_host), image, purposes, groups)
        by_group.setdefault(group, []).append(label)
    order = [g for g in GROUPS if g != OTHER]
    order += sorted(set(by_group) - set(GROUPS), key=str.casefold) + [OTHER]
    for group in (x for x in order if x in by_group):
        names = sorted(by_group[group], key=str.casefold)
        services.chips.append((group, len(names)))
        services.details.append(("Purpose", f"{group}: {', '.join(names)}"))
    for level, head in (
        (views.LOGIN, "Sign-in page first"),
        (views.OPEN, "No sign-in page at the front door (the app may still ask for its own)"),
        (views.ALLOW, "Limited to approved addresses"),
        (views.DIRECT, "Reached without passing Traefik"),
    ):
        if at[level]:
            services.details.append((head, ", ".join(at[level])))
    signed = [a for a in at[views.DIRECT] if a in own]
    if signed:
        services.details.append(("Of those, with their own sign-in", ", ".join(signed)))
    if at[views.DIRECT]:
        services.tone, services.note = "bad", f"{len(at[views.DIRECT])} skip the front door"

    copies = _Backups(records, g)
    kept = {
        copies.place(f"storage:{s['name']}")
        for s in records["storage"]
        if s["type"] in ("cifs", "nfs") and f"storage:{s['name']}" not in g.hidden
    }
    databases = sorted(
        (c["name"] for c in containers
         if (DATABASES.search(image_name(c["image"])) or re.search(r"(?i)db$", c["name"]))
         and "backup" not in c["name"].casefold()),
        key=str.casefold,
    )  # fmt: skip
    kept = sorted(kept, key=str.casefold)
    data = card("data", "Data", caption="where files are kept",
                sub=_and(kept + (["app databases"] if databases else [])))  # fmt: skip
    for machine, record in ((k, v) for k, v in copies.guests.items() if g.name(k) in kept):
        node = copies.node(record)
        where = f", a virtual machine on the {node} server" if node else ""
        data.details.append(("Network storage", f"{g.name(machine)}{where}"))
    if databases:
        data.details.append(("App databases", ", ".join(databases)))
    data.details.append(("Not collected", "which app uses which storage"))

    places = sorted({copies.place(s) for s in copies.targets}, key=str.casefold)
    covered = sum(bool(v) for v in copies.copies.values())
    machines = len(copies.guests)
    # Written in overrides.yml: no job says which machines go there, so only the count grows.
    known = {p.casefold() for p in places}
    extra = {n.strip().casefold(): n.strip() for n in reversed(backup_places)}
    extra = sorted((n for k, n in extra.items() if k not in known), key=str.casefold)
    total_places = len(places) + len(extra)
    if share is None:
        shown_places = sorted(places + extra, key=str.casefold)
    else:  # an owner may write any host here, so no share copy gets the names
        extra = [_count(len(extra), "other place", "other places")] if extra else []
        shown_places = places + extra
    backup = card("backup", "Backups", sub=_and(shown_places), figure=f"{covered}/{machines}",
                  caption="virtual machines have a backup scheduled")  # fmt: skip
    for storage in copies.targets:
        has = sum(storage in v for v in copies.copies.values())
        times = sorted({_when(j["schedule"]) for j in copies.jobs
                        if f"storage:{j['storage']}" == storage})  # fmt: skip
        backup.details.append(
            ("Copy", f"{copies.place(storage)}: {has} of {machines} machines, {_and(times)}")
        )
    if extra:
        said = _count(total_places, "place", "places")
        backup.details.append(
            ("Also copied to", f"{_and(extra)}. That makes {said}. "
                               "Which machines are copied there is not recorded.")
        )  # fmt: skip
    missing, left_out, same = copies.missing(), copies.left_out(), copies.same_hardware()
    if missing:
        backup.details.append(("No backup scheduled", ", ".join(missing)))
    for name, has in left_out:
        backup.details.append(
            ("Missing from a backup location", f"{name} is only backed up to {_and(has)}")
        )
    for machine, node in same:
        backup.details.append(
            ("Same hardware",
             f"{machine} is a virtual machine on {node}, so its copy of {node}'s machines is "
             "on the same hardware")
        )  # fmt: skip
    if any(FILE_BACKUPS.search(image_name(c["image"])) for c in containers):
        backup.details.append(
            ("Also running", "File backups in containers, which are not counted here")
        )
    backup.details.append(
        ("Limits", "This shows what is scheduled. It does not show that the last run succeeded "
                   "or that a restore works. Off-site copies are not collected.")
    )  # fmt: skip
    if missing:
        backup.tone = "bad"
        backup.note = f"{_count(len(missing), 'machine has', 'machines have')} no backup"
    elif len(left_out) == 1:
        name, has = left_out[0]
        backup.tone, backup.note = "warn", f"{name} is only backed up to {_and(has)}"
    elif left_out:
        backup.tone = "warn"
        backup.note = f"{len(left_out)} machines are missing from a backup location"
    elif same:
        backup.tone, backup.note = "warn", "one copy is on the same hardware"

    model.figures = [
        ("" if running == len(containers) else "warn", f"{running} of {len(containers)}",
         "containers running"),
        ("warn" if unchecked else "", f"{len(unchecked)} of {total}", f"apps {unsigned}"),
        ("bad" if at[views.DIRECT] else "", str(len(at[views.DIRECT])),
         "apps reached without passing Traefik"),
        ("" if covered == machines else "bad", f"{covered} of {machines}",
         "virtual machines with a backup scheduled"),
    ]  # fmt: skip
    model.totals = {"containers": len(containers), "apps": total,
                    "databases": len(databases), "places": total_places}  # fmt: skip
    model.collected = _collected(inventory["sources"])
    stale = sorted(k for k, v in inventory["sources"].items() if v.get("status") != "ok")
    if stale:
        model.collected += f". Not read this time, so figures may be old: {', '.join(stale)}"
    return model


FLAGS = {"warn": ("●", "Check"), "bad": ("▲", "Exposed")}
# (words on the line, the boxes whose selection lights it, assumed)
LINKS = (("visit", "people door apps", False), ("let through", "people door apps", False),
         ("keep files", "apps data", True), ("copied to", "data backup", False))  # fmt: skip


def _card(item) -> str:
    def part(cls, text, ours=True):
        fixed = " fixed" if ours else ""
        return f'<span class="{cls}{fixed}">{escape(text)}</span>' if text else ""

    out = part("s-title", item.label)
    out += part("s-sub", item.about) if item.about else part("s-sub", item.sub, ours=False)
    out += part("s-figure", item.figure) or '<span class="s-figure"></span>'
    out += part("s-caption", item.caption)
    if item.chips:
        out += '<span class="s-chips">' + "".join(
            f"<span>{part('s-group', name, ours=name in GROUPS)}<b class=\"fixed\">{n}</b></span>"
            for name, n in item.chips
        ) + "</span>"  # fmt: skip
    if item.tone:
        icon, word = FLAGS[item.tone]
        if item.id == "s-box:backup" and item.tone == "bad":
            word = "Missing"
        out += (f'<span class="s-flag s-{item.tone}">{part("s-word", f"{icon} {word}:")} '
                f"<span>{escape(item.note)}</span></span>")  # fmt: skip
    key = item.id.removeprefix("s-box:")
    return (f'<button type="button" class="box s-card" data-id="{item.id}" data-key="{key}" '
            f'aria-pressed="false">{out}</button>')  # fmt: skip


def draw(model) -> str:
    """The tab's markup. The page's script fills the side panel from the same model."""
    cards = [_card(item) for item in model.items]
    lines = [
        f'<div class="s-link{" s-assumed" if dashed else ""} fixed" data-path="{path}">'
        f"<i></i><span>{text}</span></div>"
        for text, path, dashed in LINKS
    ]
    flow = cards[0] + "".join(line + card for line, card in zip(lines, cards[1:], strict=True))
    figures = "".join(
        f'<li class="{f"s-{tone}" if tone else ""}"><b>{escape(number)}</b> {escape(text)}</li>'
        for tone, number, text in model.figures
    )
    direct = model.figures[2]
    bypass = ""
    if direct[0]:
        bypass = (f'<div class="s-bypass fixed"><span>▲ {direct[1]} apps go round the front door '
                  "(port forwards and tunnels)</span></div>")  # fmt: skip
    n = len(model.figures)
    columns = "" if n == 4 else f' style="grid-template-columns:repeat({n},1fr)"'
    hint = model.hint or ("Solid lines come from the inventory; the dashed line is assumed. "
                          "Backups are what is scheduled, not verified.")
    return (
        f'<div class="s-sheet"><ul class="s-figures fixed"{columns}>{figures}</ul>'
        f'<div class="s-flow">{flow}</div>{bypass}'
        '<p class="s-hint fixed">Choose a box to see what is in it.</p>'
        f'<p class="s-foot fixed">Collected {escape(model.collected)}. {escape(hint)}</p>'
        "</div>"
    )


STYLE = """
body.summary nav [data-zoom],body.summary nav label{display:none}
body.summary h1{font-family:inherit;font-weight:600;font-size:30px}
body.summary main{flex-direction:column;align-items:stretch}
body.summary #side{width:auto;position:static;max-height:none;background:#353535;font-size:14px}
body.summary:has(#side:not([hidden])) .s-hint{display:none}
.s-sheet{font-size:15px;line-height:1.45}
.s-figures{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;list-style:none;padding:0;
  margin:0 0 28px}
.s-figures li{background:#353535;border-radius:8px;padding:12px 14px;border-left:4px solid #6a6a6a;
  color:#B8B8B8}
.s-figures b{display:block;font-size:22px;color:#EDEDED}
.s-warn{--c:#e0a83a}.s-bad{--c:#ef6b64}
.s-figures li.s-warn,.s-figures li.s-bad{border-left-color:var(--c)}
.s-flow{display:flex;align-items:stretch}
.s-card{flex:1;min-width:0;display:flex;flex-direction:column;gap:6px;text-align:left;
  background:var(--tint);color:#EDEDED;border:1px solid #555;border-top:4px solid var(--hue);
  border-radius:12px;padding:18px;overflow-wrap:anywhere}
.s-card[aria-pressed=true]{border-color:#EDEDED;border-top-color:var(--hue);
  background:var(--tint);box-shadow:0 0 0 1px #EDEDED}
.s-card[data-key=people]{--hue:#7d8ca3;--tint:#3d3f42}
.s-card[data-key=door]{--hue:#4f86c6;--tint:#383f47}
.s-card[data-key=apps]{--hue:#8f76c4;--tint:#403d47}
.s-card[data-key=data]{--hue:#2f9a94;--tint:#334140}
.s-card[data-key=backup]{--hue:#a8699c;--tint:#433b42}
.s-title{font-size:20px;font-weight:600}.s-sub,.s-caption{color:#B8B8B8;min-height:1.45em}
.s-figure{font-size:40px;font-weight:600;min-height:58px;margin-top:8px}
.s-chips{display:flex;flex-direction:column;gap:3px;margin:8px 0;font-size:13px}
.s-chips>span{display:flex;justify-content:space-between;gap:8px}
.s-flag{margin-top:auto;border:1px solid var(--c);color:var(--c);background:#262626;
  border-radius:6px;padding:6px 8px;
  font-size:13px}
.s-link{width:76px;flex:none;align-self:center;text-align:center;color:#B8B8B8;font-size:12px}
.s-link i{display:block;position:relative;height:2px;background:#9a9a9a;margin:0 4px 6px}
.s-link i::after{content:"";position:absolute;right:-2px;top:-4px;border:5px solid transparent;
  border-left-color:#9a9a9a}
.s-link.s-assumed i{background:repeating-linear-gradient(90deg,#9a9a9a 0 6px,transparent 6px 11px)}
.s-link.on i::before{content:"";position:absolute;top:-3px;width:8px;height:8px;border-radius:50%;
  background:#EDEDED;animation:s-go 1.6s linear infinite}
@keyframes s-go{from{left:0}to{left:calc(100% - 8px)}}
.s-bypass{margin:14px 10% 0;border:2px solid #ef6b64;border-top:0;border-radius:0 0 12px 12px;
  height:40px;position:relative;width:46%}
.s-bypass span{position:absolute;bottom:-11px;left:50%;transform:translateX(-50%);
  background:#2D2D2D;padding:0 10px;color:#ef6b64;white-space:nowrap;font-size:13px}
.s-hint{margin:34px 0 0;background:#353535;border-radius:10px;padding:18px;color:#cfcfcf}
.s-foot{color:#B8B8B8;font-size:13px;margin:14px 0 0}
@media screen and (max-width:900px){
  .s-figures{grid-template-columns:1fr 1fr}.s-flow{flex-direction:column}
  .s-link{width:100%}.s-link i,.s-bypass{display:none}}
@media (prefers-reduced-motion:reduce){.s-link.on i::before{display:none}}
@page summary{size:A4 landscape;margin:10mm}
@media print{
  body.summary{page:summary;background:#fff;color:#111;zoom:.66}
  body.summary header{padding:0}body.summary main{padding:0}body.summary .sub{color:#333}
  body.summary #side,.s-hint{display:none}
  .s-figures{margin-bottom:18px}
  .s-figures li,.s-card,.s-card[aria-pressed=true]{background:#fff;border-color:#888;color:#111}
  .s-card,.s-card[aria-pressed=true]{border-top-color:var(--hue);box-shadow:none}
  .s-flag{background:#fff}
  .s-figures li{color:#333}.s-figures li.s-warn,.s-figures li.s-bad{border-left-color:var(--c)}
  .s-figures b,.s-chips{color:#111}.s-sub,.s-caption,.s-foot,.s-link{color:#333}
  .s-warn{--c:#8a5a00}.s-bad{--c:#b3261e}.s-bypass{border-color:#b3261e}
  .s-bypass span{background:#fff;color:#b3261e}.s-figure{font-size:28px;min-height:40px}
  .s-foot{margin-top:22px}}
"""
