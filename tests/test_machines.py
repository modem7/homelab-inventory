# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
from homelab_inventory import machines

A, B = "00:00:5e:00:53:01", "00:00:5e:00:53:02"


def host(name, kind, addresses=(), macs=()):
    return {"name": name, "kind": kind, "addresses": list(addresses), "macs": list(macs)}


def guest(name, vmid, addresses=(), macs=()):
    return {"name": name, "vmid": vmid, "addresses": list(addresses), "macs": list(macs)}


def join(hosts=(), guests=()):
    found = machines.find({"host": list(hosts), "guest": list(guests)}, [])
    canonical, ambiguous = machines.join(found)
    return {k: v for k, v in canonical.items() if k != v}, ambiguous


def test_joins_by_mac_before_anything_else():
    joined, _ = join(
        [host("laptop", "client", ["10.0.0.9"], [A])],
        [guest("vm", 1, ["10.0.0.5"], [A]), guest("other", 2, ["10.0.0.9"])],
    )
    assert joined == {f"client:{A}": "guest:1"}


def test_joins_docker_host_to_guest_by_address():
    joined, _ = join([host("dock", "docker-host", ["10.0.0.5"])], [guest("vm", 1, ["10.0.0.5"])])
    assert joined == {"docker:dock": "guest:1"}


def test_name_match_needs_no_conflicting_mac():
    joined, ambiguous = join([host("tf", "client", ["10.0.0.9"], [A])], [guest("TF", 1, [], [B])])
    assert joined == {}
    assert ambiguous == [("name", "client tf, guest TF")]


def test_two_records_of_one_kind_are_quietly_two_machines():
    joined, ambiguous = join(guests=[guest("twin", 1), guest("twin", 2)])
    assert (joined, ambiguous) == ({}, [])


def test_address_shared_by_two_guests_is_reported_not_guessed():
    joined, ambiguous = join(
        [host("dock", "docker-host", ["10.0.0.5"])],
        [guest("a", 1, ["10.0.0.5"]), guest("b", 2, ["10.0.0.5"])],
    )
    assert joined == {}
    assert ambiguous == [("ip", "docker dock, guest a, guest b")]


def test_non_addresses_never_join():
    joined, _ = join(
        [host("a", "docker-host", ["public-unnamed"]), host("b", "client", ["public-unnamed"])]
    )
    assert joined == {}
