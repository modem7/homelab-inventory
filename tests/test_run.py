# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
from homelab_inventory import records, store
from homelab_inventory.collectors.base import Result
from homelab_inventory.run import run


def container(source, host, name):
    return records.Container(source=source, host=host, name=name)


def names(inventory):
    return sorted(r["name"] for r in inventory["records"]["container"])


def test_failed_source_keeps_old_records():
    first, _ = run({"a": lambda: Result([container("a", "h", "one")])}, store.empty(), {}, "T1")

    def boom():
        raise OSError("down")

    second, problems = run({"a": boom}, first, {}, "T2")
    assert names(second) == ["one"]
    assert second["sources"]["a"] == {"status": "stale", "read": "T1", "error": "OSError"}
    assert problems == ["a: OSError: down"]


def test_first_run_failure_is_marked_failed():
    def boom():
        raise OSError("down")

    inventory, _ = run({"a": boom}, store.empty(), {}, "T1")
    assert inventory["sources"]["a"]["status"] == "failed"


def test_unreachable_host_keeps_its_containers_only():
    host = records.Host(source="a", name="nas", kind="docker-host", aliases=["NAS env"])
    first, _ = run(
        {"a": lambda: Result([host, container("a", "nas", "one")])}, store.empty(), {}, "T1"
    )
    second, problems = run({"a": lambda: Result([], stale_hosts=["NAS env"])}, first, {}, "T2")
    assert names(second) == ["one"]
    assert second["records"]["host"][0]["state"] == "unreachable since T1"
    third, _ = run({"a": lambda: Result([], stale_hosts=["NAS env"])}, second, {}, "T3")
    assert third["records"]["host"][0]["state"] == "unreachable since T1"
    assert problems == ["a: host unreachable: NAS env"]


def test_collector_public_names_apply_to_every_source():
    route = records.Route(source="b", kind="dns", name="x", targets=["1.2.3.4"])
    inventory, _ = run(
        {
            "a": lambda: Result([], public_names={"1.2.3.4": "home-wan"}),
            "b": lambda: Result([route]),
        },
        store.empty(),
        {},
        "T1",
    )
    assert inventory["records"]["route"][0]["targets"] == ["home-wan"]


def test_unreachable_node_keeps_its_guests_and_warnings_are_problems():
    node = records.Host(source="a", name="n1", kind="node", aliases=["n1"])
    guest = records.Guest(source="a", name="vm1", kind="vm", node="n1")
    first, _ = run({"a": lambda: Result([node, guest])}, store.empty(), {}, "T1")
    second, problems = run(
        {"a": lambda: Result([], stale_hosts=["n1"], warnings=["w"])}, first, {}, "T2"
    )
    assert [g["name"] for g in second["records"]["guest"]] == ["vm1"]
    assert problems == ["a: w", "a: host unreachable: n1"]
