# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
import json
import re
import subprocess

import pytest
from sample import empty_overrides, inventory

from homelab_inventory import demo
from homelab_inventory.diagram import html, layout, model, svg
from homelab_inventory.link import link


def drawn(every=False):
    inv = inventory()
    m = model.build(inv, link(inv["records"], empty_overrides()))
    return m, layout.layout(m, every)


def in_browser(script, *args) -> str:
    """Run `script` under Node with Playwright, and give back what it prints."""
    playwright = layout.node_dir() / "node_modules/playwright-core"
    done = subprocess.run(["node", "-e", script, str(playwright.resolve()), *args],
                          capture_output=True, text=True, timeout=60)  # fmt: skip
    if done.returncode == 3:
        pytest.skip("needs Chromium")
    assert done.returncode == 0, done.stderr
    return done.stdout


def test_page_is_self_contained_and_data_cannot_close_the_script():
    m, plan = drawn()
    m.items[0].details.append(("Note", "</script><b>"))
    page = html.document([("overview", "Overview", m, svg.draw(m, plan))], svg.font_face())
    assert "</script><b>" not in page
    assert 'src="http' not in page and "url(http" not in page


def test_the_arrow_from_visitors_to_cloudflare_is_straight(tmp_path):
    """A line out of the side of a box takes no room on its bottom edge."""
    assert demo.create(tmp_path)[0] == []
    script = """
const { chromium } = require(process.argv[1]);
(async () => {
  let browser;
  try { browser = await chromium.launch(); } catch (error) { process.exit(3); }
  const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
  await page.goto(process.argv[2]);
  await page.click('[data-view="access"]');
  const first = '[data-pane="access"] svg.e-lines path[fill=none]';
  console.log(await page.getAttribute(first, "d"));
  await browser.close();
})();
"""
    page = (tmp_path / "generated/diagram.html").resolve().as_uri()
    drawn_path = in_browser(script, page)
    assert "side" in (tmp_path / "generated/diagram.html").read_text(encoding="utf-8")
    assert len(set(re.findall(r"([\d.]+),", drawn_path))) == 1, drawn_path  # one x


STEP = 16  # pixels: a shorter jog in a line reads as a line that missed, not as a turn


def crooked(d) -> list[str]:
    """What is nearly, but not exactly, straight in the path of one line."""
    steps = re.findall(r"([MLQ])\s*(-?[\d.]+),(-?[\d.]+)", d)
    # A line turns at the control point of each curve; the `L`s only lead into them.
    turns = [(float(x), float(y)) for n, (c, x, y) in enumerate(steps)
             if c != "L" or n == len(steps) - 1]  # fmt: skip
    found = []
    for n, ((ax, ay), (bx, by)) in enumerate(zip(turns, turns[1:], strict=False)):
        across, down = abs(bx - ax), abs(by - ay)
        if min(across, down) > 0.1:
            found.append(f"slanted by {min(across, down):.1f} in {d}")
        elif 0 < n < len(turns) - 2 and max(across, down) < STEP:
            found.append(f"jogs by {max(across, down):.1f} in {d}")
    return found


def test_a_line_a_few_pixels_off_is_caught():
    assert crooked("M10,0 L10,50") == []
    assert crooked("M0,0 L0,11 Q0,20 9,20 L31,20 Q40,20 40,29 L40,60") == []
    assert crooked("M10,0 L13,50")  # leans
    assert crooked("M10,0 L10,23.5 Q10,25 11.5,25 L11.5,25 Q13,25 13,26.5 L13,50")  # jogs


def test_every_line_in_every_view_is_straight(tmp_path):
    """The tabs of the full page, and the counts copy at the size its stills are taken."""
    assert demo.create(tmp_path)[0] == []
    script = """
const { chromium } = require(process.argv[1]);
(async () => {
  let browser;
  try { browser = await chromium.launch(); } catch (error) { process.exit(3); }
  const found = [];
  for (const [url, height] of [[process.argv[2], 1000], [process.argv[3], 100]]) {
    const page = await browser.newPage({ viewport: { width: 1600, height } });
    await page.goto(url);
    const keys = await page.$$eval("button[data-view]", (all) => all.map((b) => b.dataset.view));
    for (const key of keys) {
      await page.click(`[data-view="${key}"]`);
      found.push(await page.$eval(`[data-pane="${key}"]`, (pane, [key, height]) => ({
        view: `${key} at ${height}`,
        paths: Array.from(pane.querySelectorAll("svg.e-lines path[fill=none]"),
                          (p) => p.getAttribute("d")),
        // The Summary's lines are bars in the page, one between each pair of cards.
        bars: Array.from(pane.querySelectorAll(".s-link i"),
                         (i) => i.getBoundingClientRect().top),
      }), [key, height]));
    }
  }
  console.log(JSON.stringify(found));
  await browser.close();
})();
"""
    pages = ("generated/diagram.html", "generated/share/share-counts.html")
    views = json.loads(in_browser(script, *((tmp_path / p).resolve().as_uri() for p in pages)))
    assert len(views) == 7  # five tabs, and the two that are stills
    faults = []
    for view in views:
        assert view["paths"] or view["bars"], f"no lines found: {view['view']}"
        faults += [f"{view['view']}: {f}" for d in view["paths"] for f in crooked(d)]
        tops = sorted(set(view["bars"]))
        faults += [f"{view['view']}: bars {a} and {b} are not level"
                   for a, b in zip(tops, tops[1:], strict=False) if b - a < STEP]  # fmt: skip
    assert faults == [], "\n".join(faults)
