# homelab-inventory

Reads Proxmox, Dockhand, UniFi, Traefik and Cloudflare, links what they report,
and writes `generated/inventory.json`, Markdown pages and a diagram.
Run it on demand from a trusted machine. The commands below run from the root of this
repo. Your settings and the output live in a separate folder of your own, shown here as
`~/homelab` and passed as `--docs`.

## Demo

An invented homelab: no credentials and no homelab needed, and it contacts no service.
From a checkout, with `uv` and Node 26:

```bash
npm ci --prefix node --omit=dev --ignore-scripts
uv run homelab-inventory demo --out demo-homelab
```

Open `demo-homelab/generated/diagram.html`. The Markdown pages sit beside it and the share
copies are in `generated/share/`. Every name and address in it is made up.

`--out` must be a new or empty folder, or an earlier demo whose settings and inventory are
unchanged. A rerun overwrites the generated pages. Screenshots are also taken if Chromium is installed (see
[Share copies](#share-copies)); without Node, only the Markdown pages are written.

## Setup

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
run in Docker keeps the old PNGs.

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
`generated/share/`, so they are refreshed with the diagram. `share-counts.html` (Summary, Overview
and Access tabs, with `share-counts-*.png`) has no service names: apps are only counted, machines
and storage are renamed, and only the plumbing (Traefik, Cloudflare, Crowdsec, Authentik)
keeps its name. Its own leak
check stops the write if any container name is still there. `share` itself
still refuses an `--out` inside `generated/` and writes the older-style `share.svg` and `share.png`.
The screenshots need Chromium: `npx --prefix node playwright-core install chromium`. Without it,
`render` warns and keeps the old pictures. If the leak check fails, `render` exits 1 and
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
shown as you wrote it on each. It cannot see a sign-in inside an
app or a gate such as Cloudflare Access, so list those under `own_login:` once you have checked
them. List apps that are open for reading on purpose under `public:`; they show as "Public,
read-only" and are not flagged. A name under any of the three that matches no app does nothing. Backups are what is scheduled,
not verified.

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
