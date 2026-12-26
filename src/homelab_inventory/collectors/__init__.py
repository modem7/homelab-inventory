# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
from . import cloudflare, dockerproxy, dockhand, proxmox, traefik, unifi

COLLECTORS = {
    "unifi": unifi.collect,
    "proxmox": proxmox.collect,
    "dockhand": dockhand.collect,
    "dockerproxy": dockerproxy.collect,
    "traefik": traefik.collect,
    "cloudflare": cloudflare.collect,
}

# Container sources: config.yml `container_source` picks one, so containers are not listed twice.
CONTAINER_SOURCES = ("dockhand", "dockerproxy")
