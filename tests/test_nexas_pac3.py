# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from struct import pack
import zlib

import pytest

from plugins.vn_nexas.archive import (
    NexasPac4,
    VARIANT as FOUR,
    INDEX,
    HEADER,
    encode_index,
)
from plugins.vn_nexas.pac3 import NexasPac3, VARIANT
from scriptneko.sdk import GameAssetError

CFG = {"variant": VARIANT, "projection": "graphics"}


def fixture(content=b"X" * 11):
    stored = zlib.compress(content)
    label = b"owned.dat".ljust(64, b"\0")
    index = encode_index(INDEX.pack(label, 12, len(content), len(stored)))
    return HEADER.pack(b"PACv", 1, 3) + stored + index + pack("<I", len(index))


def test_storage_three_always_inflates_even_when_lengths_are_equal():
    raw = fixture()
    codec = NexasPac3()
    source = BytesIO(raw)
    index = codec.inspect(source, CFG)
    (record,) = index.state.records
    assert record.expanded == record.stored == 11 and record.compressed is True
    data = BytesIO()
    codec.read_member(source, index, "0", data, CFG)
    assert data.getvalue() == b"X" * 11
    noop = BytesIO()
    codec.rebuild(source, index, {}, noop, CFG)
    assert noop.getvalue() == raw
    out = BytesIO()
    codec.rebuild(source, index, {"0": BytesIO(b"Y" * 12)}, out, CFG)
    fresh = codec.inspect(out, CFG)
    data = BytesIO()
    codec.read_member(out, fresh, "0", data, CFG)
    assert data.getvalue() == b"Y" * 12 and out.getvalue()[8:12] == pack("<I", 3)


def test_legacy_and_always_zlib_contracts_cannot_be_confused():
    raw = fixture()
    with pytest.raises(GameAssetError):
        NexasPac4().inspect(BytesIO(raw), {"variant": FOUR, "projection": "graphics"})
    other = raw[:8] + pack("<I", 4) + raw[12:]
    with pytest.raises(GameAssetError):
        NexasPac3().inspect(BytesIO(other), CFG)
    with pytest.raises(GameAssetError):
        NexasPac3().validate_config({"variant": VARIANT, "projection": "script"})
