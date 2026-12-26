# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
from homelab_inventory import records, store
from homelab_inventory.run import run


def test_missing_file_loads_as_empty(tmp_path):
    assert store.load(tmp_path / "none.json") == store.empty()


def test_save_is_stable_regardless_of_record_order(tmp_path):
    a = records.as_dict(records.Host(source="x", name="a", kind="node"))
    b = records.as_dict(records.Host(source="x", name="b", kind="node"))
    one, two = store.empty(), store.empty()
    one["records"]["host"] = [a, b]
    two["records"]["host"] = [b, a]
    store.save(tmp_path / "1.json", one)
    store.save(tmp_path / "2.json", two)
    first, second = (tmp_path / name for name in ("1.json", "2.json"))
    assert first.read_text(encoding="utf-8") == second.read_text(encoding="utf-8")
    assert store.load(tmp_path / "1.json")["records"]["host"][0]["name"] == "a"


def test_links_survive_a_round_trip_and_a_collect(tmp_path):
    saved = store.empty()
    saved["links"] = [{"from": "a", "to": "b", "kind": "runs", "label": "", "origin": "auto"}]
    store.save(tmp_path / "i.json", saved)
    loaded = store.load(tmp_path / "i.json")
    assert loaded["links"] == saved["links"]
    after, _ = run({}, loaded, {}, "T2")
    assert after["links"] == saved["links"]
