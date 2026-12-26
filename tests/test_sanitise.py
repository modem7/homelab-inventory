# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
import ipaddress

import pytest

from homelab_inventory.sanitise import sanitise


def clean(value, names=None):
    records, unnamed = sanitise({"route": [{"targets": [value]}]}, names or {})
    return records["route"][0]["targets"][0], unnamed


def test_named_public_ip_becomes_its_role():
    assert clean("1.2.3.4:444", {"1.2.3.4": "home-wan"}) == ("home-wan:444", 0)


def test_unknown_public_ip_is_counted():
    assert clean("http://9.9.9.9/x") == ("http://public-unnamed/x", 1)


def test_public_ipv6_is_replaced():
    assert clean("[4000::1111]:443") == ("[public-unnamed]:443", 1)


# Built from an integer, so no literal that looks like a real network is in the file.
ULA = str(ipaddress.IPv6Address((0xFD00 << 112) | 1))


def test_private_addresses_and_macs_survive():
    macs = "aa:bb:cc:dd:ee:ff"
    for value in ("192.168.1.10", "10.0.0.0/24", "100.64.0.1", macs, "2001:db8::1", ULA):
        assert clean(value) == (value, 0)


def test_image_tags_are_left_alone():
    records, _ = sanitise({"container": [{"image": "app:1.2.3.4"}]}, {})
    assert records["container"][0]["image"] == "app:1.2.3.4"


def test_ipv4_mapped_and_labelled_addresses_leave_nothing_behind():
    assert clean("::ffff:1.2.3.4", {"1.2.3.4": "home-wan"}) == ("home-wan", 0)
    assert clean("[::ffff:1.2.3.4]:80") == ("[public-unnamed]:80", 1)
    assert clean("ip:4000::1111") == ("ip:public-unnamed", 1)


@pytest.mark.parametrize("label", ["ip:", "ipv6:", "remote:", "source:", "ip6:", "id="])
@pytest.mark.parametrize("address", ["4000::1111", "4000:0:1:2:3:4:5:1111"])
def test_labels_do_not_hide_an_address(label, address):
    assert clean(label + address) == (label + "public-unnamed", 1)


@pytest.mark.parametrize("tail", [": refused", ".", ":"])
def test_trailing_punctuation_does_not_hide_an_address(tail):
    assert clean("4000::1111" + tail) == ("public-unnamed" + tail, 1)


def test_ipv4_inside_a_run_of_colons_is_replaced():
    assert clean("x:1.2.3.4:80:") == ("x:public-unnamed:80:", 1)


def test_address_after_a_dot_is_replaced():
    assert clean("app.1.2.3.4.nip.io") == ("app.public-unnamed.nip.io", 1)


# 6to4 holds the address after the prefix; Teredo holds the client's, inverted, at the end.
EMBEDDED = int(ipaddress.IPv4Address("1.2.3.4"))
SIXTOFOUR = str(ipaddress.IPv6Address((0x2002 << 112) | (EMBEDDED << 80) | 1))
TEREDO = str(ipaddress.IPv6Address((0x20010000 << 96) | (EMBEDDED ^ 0xFFFFFFFF)))


@pytest.mark.parametrize("address", [SIXTOFOUR, TEREDO])
def test_embedded_public_ipv4_is_replaced(address):
    assert clean(address, {"1.2.3.4": "home-wan"})[0] in (
        "home-wan",
        "public-unnamed",
    )


def test_public_registry_address_is_replaced_but_the_tag_is_kept():
    records, unnamed = sanitise({"container": [{"image": "1.2.3.4:5000/app:1.2.3.4"}]}, {})
    assert records["container"][0]["image"] == "public-unnamed:5000/app:1.2.3.4"
    assert unnamed == 1


def test_digit_label_before_an_address_does_not_hide_it():
    assert clean("web1.8.8.8.8.nip.io") == ("webpublic-unnamed.nip.io", 1)
    assert clean("web1.8.8.8.8.nip.io", {"8.8.8.8": "dns"}) == ("webdns.nip.io", 0)


def test_listed_docker_subnets_are_kept():
    records, unnamed = sanitise(
        {"container": [{"networks": ["172.40.0.5", "9.9.9.9"]}]}, {}, ["172.40.0.0/16"]
    )
    assert records["container"][0]["networks"] == ["172.40.0.5", "public-unnamed"]
    assert unnamed == 1


def test_a_private_range_too_wide_to_be_a_subnet_is_refused():
    with pytest.raises(ValueError):
        sanitise({}, {}, ["0.0.0.0/0"])
