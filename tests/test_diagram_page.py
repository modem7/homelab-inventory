# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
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
    playwright = layout.node_dir() / "node_modules/playwright-core"
    page = (tmp_path / "generated/diagram.html").resolve().as_uri()
    done = subprocess.run(["node", "-e", script, str(playwright.resolve()), page],
                          capture_output=True, text=True, timeout=60)  # fmt: skip
    if done.returncode == 3:
        pytest.skip("needs Chromium")
    assert done.returncode == 0, done.stderr
    assert "side" in (tmp_path / "generated/diagram.html").read_text(encoding="utf-8")
    assert len(set(re.findall(r"([\d.]+),", done.stdout))) == 1, done.stdout  # one x
