# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""`groups:` in overrides.yml: the owner's own groups, on every tab that groups apps."""

import pytest
from sample import container, inventory
from test_share import checkout, said

from homelab_inventory import build, overrides, store
from homelab_inventory.diagram import every, model, redact, summary, tabs
from homelab_inventory.link import link

PURPLE = "#8f76c4"
BOARD = {"name": "Board games", "colour": "#123abc", "words": ["chess", "mahjong"]}


def load(tmp_path, text):
    path = tmp_path / "overrides.yml"
    path.write_text(text, encoding="utf-8")
    return overrides.load(path)[0]


def made(*extra):
    inv = inventory(*extra)
    graph = model.shown(link(inv["records"], overrides.empty()))
    return inv, graph


def summarised(groups, *extra, purposes=None):
    inv, graph = made(*extra)
    found = summary.summary(inv, graph, purposes or {}, groups=groups)
    return "\n".join(text for i in found.items for head, text in i.details if head == "Purpose")


def test_groups_load(tmp_path):
    text = "groups:\n  - name: Board games\n    colour: '#123abc'\n    words: [chess, mahjong]\n"
    assert load(tmp_path, text)["groups"] == [BOARD]
    assert load(tmp_path, "groups:\n")["groups"] == []


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("groups: nope", "groups must be a list"),
        ("groups: [nope]", "name"),
        ("groups: [{words: [chess]}]", "name"),
        ("groups: [{name: '  ', words: [chess]}]", "name"),
        ("groups: [{name: 5, words: [chess]}]", "name"),
        ("groups: [{name: G}]", "words"),
        ("groups: [{name: G, words: []}]", "words"),
        ("groups: [{name: G, words: chess}]", "words"),
        ("groups: [{name: G, words: [5]}]", "words"),
        ("groups: [{name: G, words: ['-']}]", "words"),
        ("groups: [{name: G, words: [chess], colour: red}]", "colour"),
        ("groups: [{name: G, words: [chess], colour: '#fff'}]", "colour"),
        # Unquoted, YAML reads the colour as a comment.
        ("groups:\n  - name: G\n    words: [chess]\n    colour: #123abc\n", "colour"),
        ("groups: [{name: G, words: [chess], color: '#123abc'}]", "color"),
    ],
)
def test_a_malformed_group_is_named_in_one_line(tmp_path, text, problem):
    with pytest.raises(overrides.OverrideError) as error:
        load(tmp_path, text)
    assert problem in str(error.value) and "\n" not in str(error.value)


def test_render_reports_a_malformed_group_and_does_not_crash(tmp_path):
    docs, _ = checkout(tmp_path, "groups: [{name: G}]\n")
    errors, _ = build.render(docs)
    assert errors == ["overrides.yml: group 'G' needs words: a list of text"]


@pytest.mark.parametrize(
    ("name", "image"),
    [("Chess-Club", "example/app"), ("tiles", "example/mahjong:latest")],
)
def test_a_word_matches_the_name_or_the_image_on_the_summary_tab(name, image):
    assert summary.purpose(name, image, {}, [BOARD]) == "Board games"


def test_a_word_is_compared_the_same_way_on_every_tab():
    wanted = [{"name": "G", "words": ["Board Game"]}]
    assert summary.purpose("my-board_game (Edge)", "", {}, wanted) == "G"
    assert every.group("my-board_game", groups=wanted)[0] == "G"
    assert every.group("boar", groups=wanted)[0] == "Other"


def test_a_word_outside_ascii_does_not_match_everything():
    wanted = [{"name": "G", "words": ["шах"]}]
    assert summary.purpose("web", "", {}, wanted) == "Other"
    assert every.group("шахматы", groups=wanted)[0] == "G"


def test_purposes_win_then_groups_in_order_then_the_built_in_words():
    first = {"name": "First", "words": ["bookstack"]}
    second = {"name": "Second", "words": ["book"]}
    both = [first, second]
    assert summary.purpose("bookstack", "", {}, both) == "First"
    assert every.group("bookstack", groups=both)[0] == "First"
    assert summary.purpose("bookstack", "", {}, [second, first]) == "Second"
    written = {"bookstack": "Said"}
    assert summary.purpose("bookstack", "", written, both) == "Said"
    assert every.group("bookstack", written, groups=both)[0] == "Said"
    assert summary.purpose("pbs", "", {}, [{"name": "First", "words": ["pbs"]}]) == "First"


def test_a_built_in_name_gains_words_and_keeps_or_replaces_its_colour():
    more = [{"name": "Files and photos", "words": ["chess"]}]
    assert every.group("chess", groups=more) == ("Files and photos", "#2f9a94")
    assert every.group("nextcloud", groups=more) == ("Files and photos", "#2f9a94")
    painted = [{**more[0], "colour": PURPLE}]
    assert every.group("chess", groups=painted) == ("Files and photos", PURPLE)
    assert every.group("nextcloud", groups=painted) == ("Files and photos", PURPLE)
    assert every.group("nextcloud", {"nextcloud": "Files and photos"}, groups=painted)[1] == PURPLE


def test_a_group_without_a_colour_is_grey():
    assert every.group("chess", groups=[{"name": "G", "words": ["chess"]}]) == ("G", every.OTHER[1])
    assert every.group("x", {"x": "Board games"}, groups=[BOARD])[1] == "#123abc"


def test_every_tab_shows_the_group_and_its_colour():
    inv, graph = made(container("apps", "chess", network="front"))
    written = {"groups": [BOARD]}
    assert "G: " in summarised([{"name": "G", "words": ["web"]}])

    page = every.draw(every.every(inv, graph, written))
    assert ">Board games</u>" in page and '--c:#123abc">chess</span>' in page

    # Only a published app is coloured on the Networks tab.
    published = {"groups": [{**BOARD, "words": ["web"]}]}
    page = tabs.draw_networks(tabs.networks(inv, graph, published))
    assert '--c:#123abc">web</span>' in page


def test_the_access_tab_shows_the_group_and_its_colour():
    inv, graph = made()
    wanted = [{"name": "Board games", "colour": "#123abc", "words": ["web"]}]
    page = tabs.draw_access(tabs.access(inv, graph, {"groups": wanted}))
    assert ">Board games</div>" in page
    assert 'style="--c:#123abc">web</span>' in page


def test_the_written_pages_follow_groups(tmp_path):
    text = "groups:\n  - name: Board games\n    words: [chess, web]\n"
    docs, _ = checkout(tmp_path, text)
    store.save(docs / "generated/inventory.json", inventory(container("apps", "chess")))
    errors, _ = build.render(docs)
    assert not errors
    assert "Board games" in (docs / "generated/diagram.html").read_text(encoding="utf-8")
    share = docs / "generated/share"
    assert "Board games" in (share / "share.html").read_text(encoding="utf-8")
    counted = said_of(share / "share-counts.html")
    assert "board games" not in counted and "chess" not in counted


def said_of(path):
    text = path.read_text(encoding="utf-8")
    start, end = text.index("@font-face"), text.index("format('truetype')}")
    return (text[:start] + text[end:]).casefold()


def test_the_counts_copy_counts_an_owners_group_as_other():
    inv, graph = made(container("apps", "chess"))
    found = summary.summary(inv, graph, {}, groups=[{"name": "Zebra", "words": ["web", "quagga"]}])
    redact.counts(found, "summary")
    text = redact.model_text(found) + str([(i.chips, i.details) for i in found.walk()])
    assert "Zebra" not in text and "quagga" not in text and "Other: 3 services" in text


def test_the_counts_copy_does_not_keep_a_built_in_name_in_another_case():
    inv, graph = made()
    found = summary.summary(inv, graph, {}, groups=[{"name": "files And Photos", "words": ["web"]}])
    redact.counts(found, "summary")
    text = redact.model_text(found) + str([(i.chips, i.details) for i in found.walk()])
    assert "files and photos" not in text.casefold() and "Other: 3 services" in text


def test_the_every_app_legend_lists_every_built_in_group_without_groups():
    inv, graph = made()
    page = every.draw(every.every(inv, graph, {}))
    legend = page.split('<div class="e-legend">', 1)[1].split("</div>", 1)[0]
    assert legend == "".join(
        f'<u class="fixed" style="--c:{colour}">{name}</u>' for name, colour, _ in every.GROUPS
    )


def test_a_share_copy_cleans_a_group_name(tmp_path):
    text = "groups:\n  - name: web.example.test things\n    words: [web]\n"
    docs, out = checkout(tmp_path, text)
    from homelab_inventory.diagram import write

    assert write.share(docs, out) == []
    assert "web.example.test" not in said(out) and "things" in said(out)
