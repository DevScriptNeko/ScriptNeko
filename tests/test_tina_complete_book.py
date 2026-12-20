"""Owned native column fixtures; no game assets."""

from dataclasses import replace
from struct import pack, pack_into

import pytest

from plugins.vn_unity_container.tina_book import (
    BOOK_SCRIPT,
    TinaAdvBook,
    BookReader,
    VARIANT as LEGACY,
)
from plugins.vn_unity_container.tina_complete_book import TinaCompleteBook, VARIANT
from scriptneko.sdk import FormatError


def string(value):
    body = value.encode("utf8")
    return pack("<i", len(body)) + body + bytes(-len(body) % 4)


def owned_book(text="Hello\\nworld 100%", voice="mob/owned.ogg"):
    rows = (("Command", "Text", "Voice"), ("", text, voice))
    raw = bytearray(28)
    pack_into("<iq", raw, 16, 0, BOOK_SCRIPT)
    raw += string("owned.book") + pack("<iii", 0, 1, 2)
    for n, cells in enumerate(rows):
        raw += (
            pack("<ii", n, 3) + b"".join(string(c) for c in cells) + pack("<ii", 0, 0)
        )
    total = sum(len(c.encode("utf-16-le")) // 2 for row in rows for c in row)
    raw += string("owned grid") + pack("<iiiii", 1, total, 0, 0, 0)
    return bytes(raw)


def test_complete_literal_newline_and_native_voice_group():
    raw = owned_book()
    codec, cfg = TinaCompleteBook(), {"variant": VARIANT}
    doc = codec.parse(raw, cfg)
    assert len(doc.units) == 1 and doc.units[0].speaker == "mob"
    assert codec.render(doc, {}, cfg) == raw
    edited = codec.render(doc, {doc.units[0].key: "Changed 100%\\ntext"}, cfg)
    assert codec.parse(edited, cfg).units[0].source == "Changed 100%\\ntext"
    assert TinaAdvBook().parse(raw, {"variant": LEGACY}).units == ()


@pytest.mark.parametrize(
    "target",
    ["Removed newline", "Added\\nmore\\nnewlines", "Bad\\tcontrol", "Bad<color=red>"],
)
def test_newline_and_unknown_control_invariants(target):
    codec, cfg = TinaCompleteBook(), {"variant": VARIANT}
    doc = codec.parse(owned_book(), cfg)
    with pytest.raises(FormatError):
        codec.render(doc, {doc.units[0].key: target}, cfg)


def test_forged_snapshot_and_legacy_config_rejected():
    codec, cfg = TinaCompleteBook(), {"variant": VARIANT}
    doc = codec.parse(owned_book(), cfg)
    with pytest.raises(FormatError):
        codec.render(replace(doc, units=()), {}, cfg)
    with pytest.raises(FormatError):
        codec.parse(owned_book(), {"variant": LEGACY})


def test_supplementary_unicode_counts_native_utf16_code_units():
    codec, cfg = TinaCompleteBook(), {"variant": VARIANT}
    original = owned_book()
    doc = codec.parse(original, cfg)
    target = "Owned \U0001f408\\ntext 100%"
    edited = codec.render(doc, {doc.units[0].key: target}, cfg)
    fresh = codec.parse(edited, cfg)
    assert fresh.units[0].source == target
    reader = BookReader(edited)
    reader.string()
    assert reader.number() == 0 and reader.count(512) == 1
    cells = []
    for _ in range(reader.count(20000)):
        reader.number()
        cells.extend(c.text for c in reader.cells())
        reader.flag()
        reader.flag()
    reader.string()
    assert reader.number() == 1
    assert reader.number() == sum(len(c.encode("utf-16-le")) // 2 for c in cells)
