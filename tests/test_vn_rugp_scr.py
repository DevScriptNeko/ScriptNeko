# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic binary SCR tables only, built separately from the adapter."""

from dataclasses import replace
import struct

import pytest

from plugins.vn_rugp.scr import ScrFormat
from plugins.vn_rugp import latin
from scriptneko.formats import FormatError, FormatRegistry
from scriptneko.sdk import PluginContext
from scriptneko.sdk.testing import exercise


_ID = "vn_rugp:scr"
_CONFIG = {"variant": "amaterasu-scr-v1", "encoding": "cp932"}
_LATIN = dict(_CONFIG, glyph_map="neko-latin-pl-tr-v1")
_ITEMS = ((0xABC, "表は".encode("cp932") + b"\x03A\n"), (9, b""),
          (0, b"\x05\x02"), (5, b"\x12Left\x13\x1eA\x01"))


def _fixture(rows=_ITEMS):
    start = 12 + len(rows) * 12
    directory = struct.pack("<4sII", b"SCR\0", 0xF0000001, len(rows))
    payload = b""
    for identity, data in rows:
        directory += struct.pack("<III", start + len(payload), len(data), identity)
        payload += data + b"\0"
    return directory + payload


def _set32(offset, value):
    data = _fixture()
    return data[:offset] + struct.pack("<I", value) + data[offset + 4:]


def test_sdk_and_cp932_no_op_all_controls():
    codec = ScrFormat()
    context = PluginContext("vn_rugp")
    context.register_format(codec)
    exercise(context, formats=[(_ID, _fixture(), _CONFIG, {"scr-00000abc": "Hi[p]A[n]"})])
    doc = codec.parse(_fixture(), _CONFIG)
    assert [(u.key, u.source, u.order) for u in doc.units] == [
        ("scr-00000abc", "表は[p]A[n]", 0), ("scr-00000005", "[c]Left[d][m]A[e]", 1),
    ]
    assert all(unit.target is None and unit.speaker is None for unit in doc.units)
    assert codec.render(doc, {}, _CONFIG) == _fixture()
    assert codec.render(doc, {u.key: u.source for u in doc.units}, _CONFIG) == _fixture()
    controls = _fixture(((10, b"A\n\x01\x02\x03\x12\x13\x1e\x05"),))
    unusual = codec.parse(controls, _CONFIG)
    assert unusual.units[0].source == "A[n][e][l][p][c][d][m][r]"
    assert codec.render(unusual, {unusual.units[0].key: unusual.units[0].source}, _CONFIG) == controls


def test_two_edits_preserve_type_ids_terminators_and_nontext():
    registry = FormatRegistry()
    registry.register(ScrFormat())
    doc = registry.parse(_ID, _fixture(), _CONFIG)
    edits = {"scr-00000abc": "長い文章です[p]表[n]", "scr-00000005": "[c]R[d][m]X[e]"}
    output = registry.render(doc, edits, _CONFIG)
    assert output == _fixture(((0xABC, "長い文章です\x03表\n".encode("cp932")),
                              _ITEMS[1], _ITEMS[2], (5, b"\x12R\x13\x1eX\x01")))
    fresh = ScrFormat().parse(output, _CONFIG)
    assert [(u.key, u.source) for u in fresh.units] == list(edits.items())
    assert ScrFormat().render(fresh, {}, _CONFIG) == output


@pytest.mark.parametrize("table_type", [1, 2])
def test_amaterasu_repeated_ids_use_physical_occurrences(table_type):
    def table(rows):
        blob = _fixture(rows)
        return blob[:4] + struct.pack("<I", table_type) + blob[8:]

    rows = [(7, b"A"), (8, b"X"), (7, b""), (7, b"B"), (8, b"X"), (9, b"\x03"), (9, b"C")]
    raw = table(rows)
    codec = ScrFormat()
    doc = codec.parse(raw, _CONFIG)
    keys = [u.key for u in doc.units]
    assert keys == ["scr-00000007", "scr-00000008", "scr-00000007-3",
                    "scr-00000008-2", "scr-00000009-2"]
    assert codec.render(doc, {}, _CONFIG) == raw
    with pytest.raises(FormatError):
        codec.render(doc, {"scr-00000007-2": "Empty"}, _CONFIG)
    edits = {keys[2]: "Longer text", keys[3]: "Only this copy"}
    changed = codec.render(doc, edits, _CONFIG)
    rows[3:5] = [(7, b"Longer text"), (8, b"Only this copy")]
    assert changed == table(rows)
    fresh = ScrFormat().parse(changed, _CONFIG)
    assert [u.key for u in fresh.units] == keys
    assert [u.source for u in fresh.units] == ["A", "X", "Longer text", "Only this copy", "C"]
    assert ScrFormat().render(fresh, {}, _CONFIG) == changed


@pytest.mark.parametrize("data", [
    b"SCR", b"bad!" + _fixture()[4:], _set32(8, 0), _set32(8, 100001), _set32(12, 59),
    _set32(12, 61), _set32(16, 0xFFFFFFFF), _set32(32, 0xABC), _fixture()[:-1],
    _fixture()[:-1] + b"x", _fixture() + b"x", _fixture(((3, b"X\0Y"),)),
    _fixture(((3, b"X\x04"),)), _fixture(((3, b"[n]"),)), _fixture(((3, b"\x03"),)),
    _fixture(((3, b"\x81"),)), _fixture(((3, b"\xfa\x40"),)),  # noncanonical CP932 alias
])
def test_reject_ambiguous_malformed_or_lossy_sources(data):
    with pytest.raises(FormatError):
        ScrFormat().parse(data, _CONFIG)


@pytest.mark.parametrize("bad", [
    "", "[p][n]", "A[p]", "A[n][p]", "A[p][p][n]", "A[p]\n[n]", "A[p]\x03[n]",
    "A[p]\0[n]", "ą[p][n]", "😀[p][n]", "〜[p][n]", None, 42,
])
def test_reject_control_edits_and_nonroundtripping_encoding(bad):
    doc = ScrFormat().parse(_fixture(), _CONFIG)
    with pytest.raises(FormatError):
        ScrFormat().render(doc, {doc.units[0].key: bad}, _CONFIG)


def test_reject_unbound_snapshot_or_configuration():
    codec = ScrFormat()
    doc = codec.parse(_fixture(), _CONFIG)
    for key in ("scr-00000000", "scr-00000009", "unknown"):
        with pytest.raises(FormatError):
            codec.render(doc, {key: "x"}, _CONFIG)
    with pytest.raises(FormatError):
        codec.render(replace(doc, state=None), {}, _CONFIG)
    for config in ({}, {**_CONFIG, "encoding": "utf-8"}, {**_CONFIG, "extra": 1}):
        with pytest.raises(FormatError):
            codec.parse(_fixture(), config)


def test_pl_tr_wire_bytes_controls_reopen_and_untouched_japanese():
    letters = "ąćęłńóśźżĄĆĘŁŃÓŚŹŻçğıöşüÇĞİÖŞÜâîûÂÎÛ"
    assert latin.LETTERS == letters
    expected = b"".join(bytes((0xf2, i)) for i in range(0xc9, 0xed))
    assert len(set(expected.decode("cp932"))) == len(letters) == 36
    codec = ScrFormat()
    doc = codec.parse(_fixture(), _LATIN)
    assert codec.render(doc, {u.key: u.source for u in doc.units}, _LATIN) == _fixture()
    text = "[c]" + letters + "[d][m]日本語[e]"
    output = codec.render(doc, {doc.units[1].key: text}, _LATIN)
    assert output == _fixture((*_ITEMS[:3], (5, b"\x12" + expected + b"\x13\x1e" + "日本語".encode("cp932") + b"\x01")))
    fresh = ScrFormat().parse(output, _LATIN)
    assert fresh.units[0] == doc.units[0] and fresh.units[1].source == text
    assert codec.render(fresh, {u.key: u.source for u in fresh.units}, _LATIN) == output
    assert codec.parse(output, _CONFIG).units[1].source != text
    with pytest.raises(FormatError):
        codec.render(doc, {doc.units[1].key: text}, _CONFIG)


@pytest.mark.parametrize("char", ["\ue200", "\ue223", "😀", "ỳ", "〜", "a\u0328"])
def test_font_mode_never_substitutes_unmapped_or_reserved_text(char):
    codec = ScrFormat()
    with pytest.raises(FormatError):
        codec.render(codec.parse(_fixture(), _LATIN), {"scr-00000abc": char + "[p][n]"}, _LATIN)


@pytest.mark.parametrize("invalid", [True, None, "auto", "unverified", 1])
def test_font_map_needs_an_explicit_version(invalid):
    with pytest.raises(FormatError):
        ScrFormat().parse(_fixture(), dict(_CONFIG, glyph_map=invalid))
