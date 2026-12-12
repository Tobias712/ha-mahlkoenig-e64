"""Tests for the pure helpers in api.py."""

from __future__ import annotations

import pytest

from e64local.api import (
    format_fingerprint,
    is_grinder_hostname,
    normalize_serial,
    parse_device_info,
    parse_fingerprint,
    serial_from_hostname,
)

SERVICE_PAGE = """<html><body><script>var label = 'S/N';</script>
<div>E64 family</div>
<div style="font-size:15px;">
    S/N
</div>
<div style="font-size:25px;font-weight: bold;">
    A1B2C3 </div>
<div>MODEL</div><div style="font-weight: bold;"> E64 WS </div>
<div>FW VERSION</div><div>V01.16 build #24 from 06.08.2026 (custom)</div>
</body></html>"""


def test_parse_device_info() -> None:
    info = parse_device_info(SERVICE_PAGE)
    assert info.serial == "A1B2C3"
    assert info.model == "E64 WS"
    assert info.firmware == "V01.16 build #24"


def test_parse_device_info_missing_fields() -> None:
    info = parse_device_info("<html><body>nothing here</body></html>")
    assert (info.serial, info.model, info.firmware) == (None, None, None)


def test_fingerprint_roundtrip() -> None:
    digest = bytes(range(32))
    text = format_fingerprint(digest)
    assert text.startswith("00:01:02") and len(text) == 32 * 3 - 1
    assert parse_fingerprint(text) == digest


def test_fingerprint_wrong_length() -> None:
    with pytest.raises(ValueError):
        parse_fingerprint("AA:BB")


@pytest.mark.parametrize(
    ("hostname", "serial"),
    [
        ("hemrohsgA1B2C3", "A1B2C3"),
        ("hemrohsga1b2c3", "A1B2C3"),  # Home Assistant reports DHCP names in lower case
        ("hemrohsgA1B2C3.fritz.box", "A1B2C3"),
        ("hemrohsg", None),
        ("syncscale", None),
        ("", None),
        (None, None),
    ],
)
def test_serial_from_hostname(hostname, serial):
    assert serial_from_hostname(hostname) == serial


def test_normalize_serial_matches_hostname_spelling():
    assert normalize_serial(" a1b2c3 ") == serial_from_hostname("hemrohsga1b2c3")
    assert normalize_serial("") is None


@pytest.mark.parametrize(
    ("hostname", "expected"),
    [
        ("Mahlkoenig", True),  # name the grinder sends in its DHCP request
        ("mahlkoenig", True),
        ("hemrohsgA1B2C3", True),
        ("mahlkoenig.fritz.box", True),
        ("SyncScale", False),
        ("espressif", False),
        (None, False),
    ],
)
def test_is_grinder_hostname(hostname, expected):
    assert is_grinder_hostname(hostname) is expected
