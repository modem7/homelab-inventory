from sample import empty_overrides, inventory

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
