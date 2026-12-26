# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
import json

from fakes import FakeSession

from homelab_inventory import build, cli

CONFIG = """
dockhand: {url: "http://dh:3000"}
cloudflare: {account_id: acc}
proxmox: {url: "https://pve:8006"}
public_names: {"9.9.9.9": vps-public}
"""


def page(result):
    return {"result": result, "result_info": {"total_pages": 1}}


def test_end_to_end_writes_no_secrets_or_public_ips(tmp_path):
    (tmp_path / "inventory").mkdir()
    (tmp_path / "inventory/config.yml").write_text(CONFIG, encoding="utf-8")
    session = FakeSession(
        {
            "/api/environments": [{"id": 1, "name": "Main", "host": "9.9.9.9"}],
            "/api/containers": [{"name": "web", "labels": {"x": "CANARY"}, "command": "CANARY"}],
            "/api/host": {"hostname": "dock1"},
            "/zones": page([{"id": "z"}]),
            "/dns_records": page([{"type": "A", "name": "a.example", "content": "1.2.3.4"}]),
            "/workers/routes": page([]),
            "/cfd_tunnel": page([]),
        }
    )
    env = {"DOCKHAND_TOKEN": "CANARY", "CLOUDFLARE_TOKEN": "CANARY"}
    problems = cli.collect(tmp_path, env, lambda: session, "T1")
    text = (tmp_path / "generated/inventory.json").read_text(encoding="utf-8")
    for forbidden in ("CANARY", "1.2.3.4", "9.9.9.9"):
        assert forbidden not in text
    data = json.loads(text)
    assert data["sources"]["proxmox"]["status"] == "failed"
    assert data["records"]["host"][0]["addresses"] == ["vps-public"]
    assert any("PROXMOX_TOKEN is not set" in p for p in problems)

    build.render(tmp_path)
    found = (tmp_path / "generated").iterdir()
    pages = "".join(p.read_text(encoding="utf-8") for p in found if p.is_file())
    assert "a.example" in pages
    for forbidden in ("CANARY", "1.2.3.4", "9.9.9.9"):
        assert forbidden not in pages
