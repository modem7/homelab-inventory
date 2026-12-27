# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
import json
import re
import subprocess

import pytest
from sample import container, empty_overrides, inventory

from homelab_inventory import demo
from homelab_inventory import records as r
from homelab_inventory.diagram import every, layout, model, redact, summary, tabs, write
from homelab_inventory.link import link


def made(inv=None, **written):
    inv = inv or inventory()
    graph = model.shown(link(inv["records"], empty_overrides()))
    return inv, graph, every.every(inv, graph, written)


def _contrast(one, two):
    def light(colour):
        parts = (int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5))
        r, g, b = (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    high, low = sorted((light(one), light(two)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def apps(m):
    return [i for i in m.walk() if i.id.startswith("e-box:") and i.group]


def test_a_published_app_says_how_it_comes_in_and_where_its_address_is():
    _, _, m = made()
    web = next(i for i in apps(m) if i.label == "web" and i.via)
    heads = [h for h, _ in web.details]
    assert web.via == "traefik" and "Web address" in heads and "Comes in through" in heads
    assert ("Web address", "web.example.test") in web.details


def test_the_markup_holds_no_link_and_no_data_outside_text():
    _, _, m = made()
    page = every.draw(m)
    assert "href=" not in page and "<a " not in page
    assert "web.example.test" not in redact.html_text(page)  # addresses live in the panel only
    assert 'id="e-sheet"' in page


def test_a_share_copy_cleans_the_popup_and_the_page_text():
    inv, graph, m = made()
    rules = redact.rules(inv, graph)
    redact.apply(m, rules)
    page = every.draw(m)
    said = redact.model_text(m) + redact.html_text(page)
    assert "web.example.test" not in said and "10.0.0.20" not in said


def test_group_colours_are_readable_and_none_looks_like_attention():
    for name, colour, _ in (*every.GROUPS, (*every.OTHER, "")):
        assert colour not in ("#e0a83a", "#ef6b64"), name
        assert _contrast(colour, "#333333") >= 3, name


def test_helpers_sit_under_the_app_they_belong_to():
    cs = [
        {"name": "Wiki", "labels": {}},
        {"name": "Wiki-db", "labels": {}},
        {"name": "Redis", "labels": {"com.docker.compose.project": "p",
                                    "com.docker.compose.service": "redis"}},
        {"name": "Shop", "labels": {"com.docker.compose.project": "p",
                                   "com.docker.compose.service": "shop"}},
        {"name": "Mailer", "labels": {"com.docker.compose.project": "p",
                                     "com.docker.compose.service": "mailer",
                                     "com.docker.compose.depends_on": "shop:started"}},
    ]
    assert every._parents(cs, {"Shop", "Wiki"}) == {"Wiki-db": "Wiki", "Mailer": "Shop"}
    assert re.search(r"^[A-Z]", every.group("Nextcloud-Sync")[0])


def webs(m):
    return sorted((i.group, i.details[1][1]) for i in apps(m) if i.label == "web")


# A label of the Summary tab, and one only the owner has.
@pytest.mark.parametrize("group", ["Running the homelab", "Games"])
def test_purposes_move_an_app_as_on_the_summary_tab(group):
    _, _, m = made(purposes={"WEB": group})
    assert [g for g, _ in webs(m)] == [group, group]
    assert all(i.details[0] == ("Used for", group) for i in apps(m) if i.label == "web")
    page = every.draw(m)
    # A heading over the published one. Only ours is marked as fixed text.
    fixed = " fixed" if group in every.OURS else ""
    assert f'<div class="e-ch{fixed}">{group}</div>' in page
    assert f">{group}</u>" in page  # and in the legend
    assert page.count(">web</span>") == 2  # neither is dropped for having a new group
    # Our own headings are left out of the share copies' leak check; the owner's are not.
    assert (group in redact.html_text(page)) is (group not in every.OURS)


def test_a_purpose_can_name_one_host_as_on_the_summary_tab():
    _, _, m = made(purposes={"web (Edge)": "Games"})
    assert webs(m) == [("Games", "Edge"), ("Other", "Apps")]


def test_the_access_tab_follows_purposes_too():
    inv, graph, _ = made()
    m = tabs.access(inv, graph, {"purposes": {"web": "Games"}})
    page = tabs.draw_access(m)
    assert ">Games</div>" in page and ">web</span>" in page
    assert "Games" in redact.html_text(page)


def test_a_share_copy_cleans_a_group_the_owner_named():
    inv, graph, m = made(purposes={"web": "web.example.test things"})
    redact.apply(m, redact.rules(inv, graph))
    assert "web.example.test" not in every.draw(m)


def test_a_group_of_the_owners_gets_the_colour_for_any_other():
    assert every.group("web", {"web": "Games"})[1] == every.OTHER[1]


def test_a_load_balancer_is_part_of_the_network():
    assert every.group("haproxy")[0] == "Network and management"


@pytest.mark.parametrize("box", [".e-servers{", ".e-backups{"])
def test_columns_fit_any_number_of_servers(box):
    rule = every.STYLE.split(box, 1)[1].split("}", 1)[0]
    assert "repeat(auto-fit," in rule and "calc(" not in rule


def test_a_purpose_can_name_the_traefik_host():
    inv, graph, m = made(purposes={"web (Apps)": "Games"})
    assert webs(m) == [("Games", "Apps"), ("Other", "Edge")]
    written = {"purposes": {"web (Apps)": "Games"}}
    assert "Games" in tabs.draw_access(tabs.access(inv, graph, written))
    purposes = summary.summary(inv, graph, written["purposes"])
    assert any("Games: web" in text for c in purposes.items for _, text in c.details)


def test_the_networks_tab_follows_purposes():
    inv, graph, _ = made()
    written = {"purposes": {"web (Apps)": "Running the homelab"}}
    page = tabs.draw_networks(tabs.networks(inv, graph, written))
    assert f'--c:{every.COLOURS["Running the homelab"]}">web</span>' in page


def test_the_written_diagram_hands_purposes_to_the_networks_tab():
    inv, graph, _ = made()
    written = {"purposes": {"web (Apps)": "Running the homelab"}}
    tab = next(m for key, _, m, _ in write._models(inv, graph, written) if key == "networks")
    assert f'--c:{every.COLOURS["Running the homelab"]}">web</span>' in tabs.draw_networks(tab)


def test_the_counts_copy_does_not_keep_a_group_the_owner_named():
    inv, graph, _ = made()
    model_ = summary.summary(inv, graph, {"web": "Zebra things"})
    redact.counts(model_, "summary")
    said = redact.model_text(model_) + str([(i.chips, i.details) for i in model_.walk()])
    assert "Zebra" not in said and "Other: 3 services" in said


def server_of(m, label):
    return next(i for i in m.items if i.id.startswith("e-box:server") and i.label == label)


def heads(page):
    """Server name -> the line under it."""
    found = re.findall(r'<h2>([^<]*)</h2><p class="fixed">([^<]*)</p>', page)
    return dict(found)


def test_a_server_outside_proxmox_is_called_a_separate_server_once():
    inv, graph, m = made()
    assert server_of(m, "Edge").caption == "separate server"
    assert server_of(m, "Edge").about == "separate server"
    for page in (every.draw(m), tabs.draw_overview(tabs.overview(inv, graph, {}))):
        assert heads(page)["Edge"] == "separate server"
        assert heads(page)["Pve1"] == "home server · 3 virtual machines"


def test_one_container_is_counted_in_good_english():
    inv, graph, m = made()
    pages = (every.draw(m), tabs.draw_overview(tabs.overview(inv, graph, {})),
             tabs.draw_networks(tabs.networks(inv, graph)))
    for page in pages:
        assert not re.search(r"\b1 containers", page)
    assert ">1 container<" in pages[0] and "1 container</p>" in pages[2]
    assert "2 containers" in pages[0]


def test_a_separate_server_still_gets_the_one_copy_warning(monkeypatch):
    # Only items with a caption are flagged.
    monkeypatch.setattr(every._Backups, "left_out", lambda self: [("Edge", ["vault"])])
    _, _, m = made()
    edge = server_of(m, "Edge")
    assert (edge.tone, edge.note) == ("warn", "Only backed up to vault")


def test_a_guest_whose_node_is_unknown_is_still_a_virtual_machine():
    _, _, m = made(inventory(
        r.Guest("proxmox", "lone", "vm", vmid=200, node="elsewhere"),
        r.Host("dockhand", "lone", "docker-host"),
        container("lone", "web"),
    ))  # fmt: skip
    assert server_of(m, "Lone").caption == "1 virtual machine"


@pytest.mark.parametrize(("vmids", "said"), [((101,), "1 virtual machine"),
                                             ((101, 102), "2 virtual machines")])
def test_machines_without_containers_are_counted_in_good_english(vmids, said):
    inv = inventory()
    inv["records"]["guest"] = [g for g in inv["records"]["guest"] if g["vmid"] in (100, *vmids)]
    _, _, m = made(inv)
    rest = next(i for i in m.walk() if i.label == "Machines without containers")
    assert rest.caption == said


# Where the words on the Access tab's lines sit, and the front door boxes they can hide behind.
PROBE = r"""
const {chromium} = require(process.argv[1]);
(async () => {
  let browser;
  try { browser = await chromium.launch(); } catch { process.exit(77); }
  try {
    const found = {};
    for (const width of [800, 1280, 1600, 2400]) {
      const page = await browser.newPage({viewport: {width, height: 1000}});
      await page.goto(process.argv[2]);
      await page.click('[data-view="access"]');
      found[width] = await page.evaluate(() => {
        const pane = document.querySelector('[data-pane="access"]');
        const rect = (e) => e.getBoundingClientRect();
        const label = rect([...pane.querySelectorAll("text.e-lab")]
          .find((t) => t.textContent === "skips the front door"));
        const hidden = [...pane.querySelectorAll(".e-node, .e-server")].map(rect).filter((b) =>
          label.left < b.right && label.right > b.left
          && label.top < b.bottom - 2 && label.bottom - 3 > b.top).length;
        // The corners of each line. Only the rerouted one has three.
        const svg = pane.querySelector("svg.e-lines");
        const corners = [...svg.querySelectorAll('path[fill="none"]')].map((p) =>
          [...p.getAttribute("d").matchAll(/Q[^,]+,(\S+)/g)].map((m) => Number(m[1])));
        const round = corners.find((c) => c.length === 3);
        if (!round) return {hidden};
        const top = svg.getBoundingClientRect().top;
        const servers = rect(pane.querySelector(".t-servers")).top - top;
        const front = rect(pane.querySelector('[data-node="a-box:traefik"]')).bottom - top;
        const bus = round[1];
        const lanes = corners.filter((c) => c !== round).flat()
          .filter((y) => y > front && y < servers);
        return {hidden, above: servers - bus, below: bus - Math.max(...lanes)};
      });
      await page.close();
    }
    console.log(JSON.stringify(found));
  } finally { await browser.close(); }
})();
"""


def test_the_line_that_skips_the_front_door_is_clear_of_boxes_and_arrows(tmp_path):
    assert demo.create(tmp_path)[0] == []
    page = (tmp_path / "generated/diagram.html").as_uri()
    library = str(layout.node_dir() / "node_modules/playwright-core")
    done = subprocess.run(["node", "-e", PROBE, library, page], capture_output=True,
                          text=True, timeout=120, check=False)  # fmt: skip
    if done.returncode == 77:
        pytest.skip("Chromium is not installed")
    assert done.returncode == 0, done.stderr
    found = json.loads(done.stdout)
    assert {width: f["hidden"] for width, f in found.items()} == dict.fromkeys(found, 0)
    for width in ("800", "1600"):
        # An arrowhead is 9 px tall, and the line must not touch it or the lanes over it.
        assert found[width]["above"] >= 18 and found[width]["below"] >= 8, found[width]
