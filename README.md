# homelab-inventory

A command line tool that reads Proxmox, Dockhand or a Docker socket proxy, UniFi, Traefik and
Cloudflare, links what they report, and writes Markdown pages and diagrams of the homelab.
Run it on demand from a trusted machine: there is no server to keep running.

**[Live demo](https://modem7.github.io/homelab-inventory/)** of an invented homelab.

![The Summary tab of the demo: the homelab in five boxes, with what needs a look](https://modem7.github.io/homelab-inventory/summary.png)

![The Every app tab of the demo: each app on the server it runs on](https://modem7.github.io/homelab-inventory/every.png)

## Demo

An invented homelab: no credentials and no homelab needed, and the demo contacts no service.
You need git, `uv` and Node 26.

```bash
git clone https://github.com/modem7/homelab-inventory
cd homelab-inventory
npm ci --prefix node --omit=dev --ignore-scripts
uv run homelab-inventory demo --out demo-homelab
```

Open `demo-homelab/generated/diagram.html`. The Markdown pages sit beside it and the share
copies are in `generated/share/`. Every name and address in it is made up.

Chromium is only needed for screenshots. Without it the pages and diagram are still written,
with a warning that the pictures were not. To have them, install it and run the demo again:

```bash
npx --prefix node playwright-core install chromium
```

On Linux, if Chromium still does not start, install its system libraries too, with
`npx --prefix node playwright-core install-deps chromium` (it uses the system package manager,
so it needs root).

`--out` must be a new or empty folder, or an earlier demo whose settings and inventory are
unchanged. A rerun overwrites the generated pages. Without Node, only the Markdown pages are
written.

## Setup

The commands below run from the root of this repo. Your settings and the output live in a
separate folder of your own, shown here as `~/homelab` and passed as `--docs`.

1. Create `~/homelab/inventory/config.yml`; `config.example.yml` shows the options.
2. Copy `.env.example` to `.env` in this repo and fill it in. Never commit it.

| Secret | Where to create it | Access |
|---|---|---|
| `PROXMOX_TOKEN` | Proxmox API token, `user@realm!name=secret` | `PVEAuditor` |
| `DOCKHAND_TOKEN` | Dockhand profile, API tokens | **full admin on the free edition** |
| `CLOUDFLARE_TOKEN` | Cloudflare API tokens | Zone, DNS, Workers Routes and Tunnel read |
| `UDMP_*` | see [udmp-monitor](https://github.com/modem7/udmp-monitor#setup) | read-only |

UniFi certificates are not checked unless `UDMP_VERIFY_SSL=true`, so on that
connection the login and API key rely on your LAN being trusted. Proxmox
certificates are checked unless `verify_tls: false`.

`dockhand.addresses` supplies or overrides host addresses, by environment name, and
`private_ranges` lists internal subnets outside RFC 1918 to keep as they are.

Your tokens are sent to whatever URLs `config.yml` names, so only run against a
checkout whose `config.yml` you trust. Over `http://` (Dockhand, Traefik) traffic, including
the Dockhand admin token, is unencrypted.

## Collectors

Container data comes from one collector, chosen by `container_source` in `config.yml`
(`dockhand` or `dockerproxy`), but nothing after it depends on that. A collector returns
neutral `Host` and `Container` records (`records.py`); the linker, pages and diagram read
only those. Keep tool-specific names, IDs and fields inside `collectors/<tool>.py`.
`tests/test_collector_contract.py` checks both halves. If only one container source has a
section, it is used; if both do, `container_source` is required.

`dockerproxy` reads a read-only Docker socket proxy on each host (`GET /info` and
`GET /containers/json` only; it never calls inspect, which returns environment variables).
Give it a `hosts` list of `name`, `url` and optional `address`. The proxy must allow only
GET and only those two paths; never point it at a raw Docker socket.

## Run

```bash
uv run homelab-inventory run --docs ~/homelab
```

`collect` only reads the homelab. `render` only rebuilds the links and pages from
the saved inventory, with no network and no secrets.

Or in Docker:

```bash
docker build -t homelab-inventory .
docker run --rm --network host --user "$(id -u):$(id -g)" --env-file .env -v "$HOME/homelab:/docs" homelab-inventory run --docs /docs
```

Exit status 1 from `collect` or `run` means a source or host could not be read
(its previous data is kept and marked stale). From `render` or `run` it means
`inventory/overrides.yml` is badly shaped or names something that does not exist (only a warning while a source is down), or,
from `render`, that there is no saved inventory yet. `render` and `run` also exit
1 if the diagram could not be drawn (Node or its packages are missing); the pages
are still written. `share` exits 1 and writes nothing if it finds a removed value
in its output, the overrides are bad or match nothing, there is no inventory,
`--out` is inside `generated/` or Node fails.

## Limits

- Written for Linux. CI runs on Ubuntu only; macOS and Windows are not checked there.
- The tests and CI use invented data and faked API replies. They do not check any collector
  against a live service, and no minimum version of those services is stated.
- Backups are what is scheduled, not verified: nothing checks that a backup ran or restores.
- It cannot see a sign-in inside an app, or a gate such as Cloudflare Access (see
  [Overrides](#overrides)).
- No image is published, and CI does not build the `Dockerfile`.

## How it differs from Labdex and Scanopy

Checked in each project's own repository and documentation on 24 December 2026. Both may have changed since.

- **This tool**: command line, run on demand. Reads the Proxmox, Dockhand or Docker socket
  proxy, UniFi, Traefik and Cloudflare APIs, and writes Markdown pages and diagrams. There is
  no server to keep running.
- **[Labdex](https://github.com/darknesshyper/labdex)** (MIT): a web app that runs scheduled
  scans over read-only service APIs and SSH. Proxmox, Docker and Traefik are among its
  sources; no UniFi or Cloudflare source was seen. Outputs include a web inventory and
  topology, runbooks, Markdown, HTML, SVG, PNG and drawio. It is very new: its first release
  was in December 2026.
- **[Scanopy](https://github.com/scanopy/scanopy)** (AGPL-3.0 community edition, and a
  commercial one): a server with a scanning daemon. Proxmox (beta), Docker and UniFi are among
  its integrations; no Traefik or Cloudflare API integration is listed. Outputs include
  topology views, a REST API, and CSV, PNG, SVG and Mermaid exports.

## Diagram

`render` and `run` also write `generated/diagram.html` (open it locally) and
`generated/diagram.svg`. They need Node 26; outside Docker, install the packages
once:

```bash
npm ci --prefix node --omit=dev --ignore-scripts
```

## How the images are made

![How the images are made](docs/how-images-are-made.svg)

`collect` is the only step that reads the homelab. Everything after `generated/inventory.json`
works from that file, so `render` can redraw without a network or secrets. The SVG and HTML
need Node; the screenshots also need Chromium, which the Docker image does not include, so a
run in Docker keeps the old PNGs, except `share-counts-*.png`, which it deletes.

## Share copies

```bash
uv run homelab-inventory share --docs ~/homelab --out ~/homelab-share
```

Writes `share.html`, `share.svg` and `share.png`. By default they hold no IP or
MAC addresses, subnets, ports or public hostnames. `--keep addresses` and
`--keep public-names` put those back; `--hide machine-names` also renames
machines and storage. Records listed under `hide:` never appear. Read the picture before you
post it: names of containers, machines, storage and images are kept (an image name can
carry your user name), and free text is only cleaned of the things listed here.

The share page includes the Summary tab, redacted and checked like the others.

`render` and `run` also write the default `share.html` (no `--keep` or `--hide` flags, so it keeps machine and
storage names) plus
`share-summary.png` and `share-every.png`, screenshots of its Summary and Every app tabs, to
`generated/share/`, so they are refreshed with the diagram.

`share-counts.html` (Summary and Overview tabs, with `share-counts-*.png`) is the copy to publish.
Apps are only counted, machines are `server A`, `server B` and so on, with `guest A1` for a guest on
server A (the names are made up, and the Overview says so), and only the plumbing (Traefik,
Cloudflare, CrowdSec, Authentik) keeps its name. It leaves out how apps are protected, port
forwards, tunnels, warnings, and which machines are backed up when: only the number of backup places
is given, and the Overview draws one line from all servers together to one box. Apps are not listed
by purpose, and Proxmox virtual machines and LXC containers are both counted as guests. Its PNGs are
stills: they leave out the buttons. What may appear is a list in `diagram/publish.py`, so anything
added later stays out until it is named there. Its own leak check stops the write if any container
name is still there, or if a machine is not one of those made-up names. `render` deletes every
`share-counts-*.png` before it takes new ones.

`share` itself
still refuses an `--out` inside `generated/` and writes the older-style `share.svg` and `share.png`.
The screenshots need Chromium: `npx --prefix node playwright-core install chromium`. Without it,
`render` warns, keeps the old `share-*.png` and leaves no `share-counts-*.png`. If the leak check fails, `render` exits 1 and
leaves the old copies.

To run it in Docker, mount the output folder as well:

```bash
mkdir -p ~/homelab-share
docker run --rm --network none --user "$(id -u):$(id -g)" -v "$HOME/homelab:/docs" -v "$HOME/homelab-share:/out" homelab-inventory share --docs /docs --out /out
```

## Overrides

`diagram.html` has five tabs. **Summary** opens first: the homelab in five boxes and plain
language, with what needs a look, and it prints on one A4 landscape page. **Access** shows only what a Traefik route, tunnel or
port forward leads to, grouped by the login in front of it. **Networks** shows each
Docker network and which ones Traefik is on. **Overview** and **Every app** show the
machines, read from the top down. To keep them small, guests that only take web traffic
share a card, as do guests with no line at all (in Every app, only those with no apps). Machine names are drawn with a capital first letter; the Markdown pages keep
them as recorded. Forward auth counts as a login by itself; list a Traefik chain that contains
it under `auth_middlewares:`, because chains are not expanded. `ignore:` silences an
expected entry in `unmatched.md`, but not a backup job, nor one port forward on its
own.

The Summary tab works out what each app is for from its name and image; `purposes:` corrects
a group on that tab, on Access and on Every app (and its colour on Networks), and an app it cannot place is listed under
"Other". The tabs group by themselves under slightly different headings; a group you name is
shown as you wrote it on each tab that names groups. It cannot see a sign-in inside an
app or a gate such as Cloudflare Access, so list those under `own_login:` once you have checked
them. List apps that are open for reading on purpose under `public:`; they show as "Public,
read-only" and are not flagged. A name under any of the three that matches no app does nothing. Backups are what is scheduled,
not verified.

`groups:` in `inventory/overrides.yml` adds your own groups to those tabs:

```yaml
groups:
  - name: Board games       # required
    colour: "#8f76c4"       # optional, "#rrggbb" in quotes; without it, the "Other" grey
    words: [chess, mahjong] # required
```

An app belongs to a group when its name holds one of the words; the Summary tab looks at
the image name too. Case, spaces and punctuation are ignored. `purposes:` for an app comes
first, then your groups in the order listed, then the built-in words. A group with the
exact name of a built-in one adds words to it (the built-in groups differ a little between
tabs), and `colour` then replaces its colour. `share.html` shows your group names, cleaned
like other text; the counts-only copy does not list apps by group.

`backup_places:` lists places that hold copies but are in no Proxmox backup job, such as
the targets of a file backup:

```yaml
backup_places:
  - example-offsite
```

The Backups card on the Summary tab names them and counts them with the others; a name already
on that card counts once, whatever its case. They change nothing about which machines are
covered. Share copies only say how many there are, never their names. Write names, not
addresses: two public addresses would count as one place.

`inventory/overrides.yml` adds what no API can report: hosts, links, records to
hide, and records to show in the diagram's Ingress column (`overview:`, for a
container or a drawn machine that is not a Proxmox node or guest). See `overrides.example.yml`.

## Development

```bash
npm ci --prefix node --omit=dev --ignore-scripts
uv sync && uv run pytest && uv run ruff check .
```

`tests/test_leak_guard.py` fails on any tracked file that holds a public address, MAC or
domain not made for examples. The rules and the exceptions are in `tests/leak_guard.py`.
Binary files fail too, because they cannot be checked.

A bare name with one of these endings is not seen, because file names and code use them:
`.at`, `.id`, `.is`, `.sh`, `.md`, `.py`, `.to`, `.group`, `.network`, `.one`, `.top`, `.host`,
`.page`, `.link`, `.name`, `.jobs`, `.direct`, `.health`, `.place`, `.run`, `.box`, `.click`,
`.domains`. Nor is any ending that is not in the list in `tests/leak_guard.py`.

## Licence

[AGPL-3.0-or-later](LICENSE), with attribution terms in [NOTICE](NOTICE). Versions released before the change remain available under MIT.
