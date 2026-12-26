"""Synthetic, independent plaintext MLT fixtures. No archives or game files."""

from dataclasses import replace

import pytest

from plugins.vn_rugp.mlt import MltFormat
from scriptneko.formats import FormatRegistry, FormatError
from scriptneko.sdk import PluginContext
from scriptneko.sdk.testing import exercise


_EN = {"variant": "xami-mlt-v1", "source_language": "en"}
_JA = dict(_EN, source_language="ja")
_FORMAT = MltFormat()
_ID = "vn_rugp:mlt"
_RAW = ("\ufeffSCR 15 UTF-8\r\n3\r\n; fixture\r\n"
        "[00000B|jp] 右へ\\p！\r\n[00000b|en] Right\\p!\r\n"
        "[00000A|en] Left\\narrow // Keep me\r\n"
        "[a|jp] 左\\n矢印\r\n [B|ru] Old\\p!  // Note\r\n"
        "[00000a] Existing\\nvalue\r\n\r\n[0000Ff|en] Cat: wait.").encode()


def test_sdk_and_native_output_slot():
    context = PluginContext("vn_rugp")
    context.register_format(_FORMAT)
    exercise(context, formats=[(_ID, _RAW, _EN, {"mlt-000000ff": "Kot: czekaj.",
                                                   "mlt-0000000b": "W prawo\\p!"})])
    doc = _FORMAT.parse(_RAW, _EN)
    assert [(u.key, u.source, u.target, u.order) for u in doc.units] == [
        ("mlt-0000000b", "Right\\p!", "Old\\p!", 0),
        ("mlt-0000000a", "Left\\narrow", "Existing\\nvalue", 1),
        ("mlt-000000ff", "Cat: wait.", None, 2),
    ]
    assert not any(u.speaker for u in doc.units)
    assert _FORMAT.render(doc, {}, _EN) == _RAW
    assert _FORMAT.render(doc, {u.key: u.target for u in doc.units if u.target}, _EN) == _RAW


@pytest.mark.parametrize("config", [_EN, _JA])
def test_mixed_byte_exact_only_target_cells(config):
    registry = FormatRegistry()
    registry.register(_FORMAT)
    doc = registry.parse(_ID, _RAW, config)
    left = "Strzałka\\nlewo"
    right = "W prawo\\p!"
    first, second = doc.units[:2]
    if config == _JA:
        assert [u.source for u in doc.units] == ["右へ\\p！", "左\\n矢印"]
    edited = registry.render(doc, {first.key: right, second.key: left}, config)
    assert edited == _RAW.replace(b"Existing\\nvalue", left.encode()).replace(b"Old\\p!", right.encode())
    for language in (_JA, _EN):
        fresh = MltFormat().parse(edited, language)
        assert [u.target for u in fresh.units[:2]] == [right, left]
        assert [(u.key, u.source) for u in fresh.units] == [
            (u.key, u.source) for u in _FORMAT.parse(_RAW, language).units]


@pytest.mark.parametrize("eol", [b"\n", b"\r\n", b""])
def test_insert_output_slot_and_preserve_missing_terminator(eol):
    raw = b"SCR 1 utf8\n2\n[AB|en] First\n[aa|en] Last" + eol
    doc = _FORMAT.parse(raw, _EN)
    edited = _FORMAT.render(doc, {doc.units[1].key: "Last", doc.units[0].key: "Uno"}, _EN)
    assert edited == (b"SCR 1 utf8\n2\n[AB|en] First\n[AB|ru] Uno\n[aa|en] Last"
                      + (eol or b"\n") + b"[aa|ru] Last" + eol)
    fresh = MltFormat().parse(edited, _EN)
    assert [u.target for u in fresh.units] == ["Uno", "Last"]
    assert _FORMAT.render(fresh, {u.key: u.target for u in fresh.units}, _EN) == edited


@pytest.mark.parametrize("header", ["SCR 0", "SCR 12 Shift-JIS"])
def test_cp932_trail_byte_backslash_and_unrepresentable_translation(header):
    raw = (header + "\r\n1\r\n[ffffFFFF|jp] 表\\rです\r\n[FFFFFFFF|ru]\r\n").encode("cp932")
    doc = _FORMAT.parse(raw, _JA)
    unit, = doc.units
    assert (unit.source, unit.key, unit.target) == ("表\\rです", "mlt-ffffffff", None)
    assert _FORMAT.render(doc, {}, _JA) == raw
    edited = _FORMAT.render(doc, {unit.key: "表\\r次"}, _JA)
    assert edited == raw[:-2] + "表\\r次\r\n".encode("cp932")
    assert MltFormat().parse(edited, _JA).units[0].target == "表\\r次"
    with pytest.raises(FormatError):
        _FORMAT.render(doc, {unit.key: "ź\\rą"}, _JA)


def test_game_controls_survive_visible_escape_roundtrip():
    tags = r"\e\l\f\p\r\c\d\m\n"
    raw = ("SCR 1 UTF-8\n1\n[12|en] Text" + tags + "\n").encode()
    doc = _FORMAT.parse(raw, _EN)
    unit, = doc.units
    assert unit.source == "Text" + tags
    out = _FORMAT.render(doc, {unit.key: "短い" + tags}, _EN)
    assert MltFormat().parse(out, _EN).units[0].target == "短い" + tags
    for invalid in [tags[:-2], tags.replace(r"\c\d", r"\d\c"), tags + r"\n"]:
        with pytest.raises(FormatError):
            _FORMAT.render(doc, {unit.key: invalid}, _EN)


def test_target_before_source_preserves_comments_and_separator():
    raw = b"SCR 2 UTF8\n1\n[0]old//note\n  [0|en] Anon: call\n"
    doc = _FORMAT.parse(raw, _EN)
    unit, = doc.units
    assert unit.target == "old"
    assert unit.speaker is None
    for text, cell in (("New", b"New"), (" New", b"  New")):
        edited = _FORMAT.render(doc, {unit.key: text}, _EN)
        assert edited == raw.replace(b"old", cell)
        assert MltFormat().parse(edited, _EN).units[0].target == text
    with pytest.raises(FormatError):
        _FORMAT.render(doc, {unit.key: "ends/"}, _EN)


def test_source_ids_stable_when_reordered_and_same_text():
    rows = [b"[01|en] Same\n", b"[0A|en] Same\n"]
    snapshot = b"\xef\xbb\xbfSCR 6\n2\n"
    first = _FORMAT.parse(snapshot + b"".join(rows), _EN)
    second = _FORMAT.parse(snapshot + b"".join(reversed(rows)), _EN)
    assert [u.key for u in first.units] == [u.key for u in reversed(second.units)]
    edited = _FORMAT.render(second, {first.units[0].key: "Łąka"}, _EN)
    reread = MltFormat().parse(edited, _EN)
    assert [u.target for u in reread.units] == [None, "Łąka"]


@pytest.mark.parametrize("value", ["", " ", "line\n[42|en] add", "a\r", "\0", "x//comment",
                                    "a\u2028b", "\\", r"bad\t", r"bad\\", "\ud800", None])
def test_reject_unsafe_edits(value):
    doc = _FORMAT.parse(_RAW, _EN)
    with pytest.raises(FormatError):
        _FORMAT.render(doc, {doc.units[-1].key: value}, _EN)


@pytest.mark.parametrize("raw", [
    b"SCR\0\x01\0\0", b"SCR 0 utf-16\n1\n[1|en] x", b"SCR 0 UTF-8\n1\n[1|en] \xff",
    b"\xef\xbb\xbfSCR 0 Shift-JIS\n1\n[1|en] x", b"SCR 4294967296\n1\n[0|en] x",
    b"SCR 0\n2\n[1|en] x\n[1|jp] y", b"SCR 0\n1\n[1|en] x\n[2|en] y",
    b"SCR 0\n1\n[1|en] x\n[01|en] y", b"SCR 0\n1\n[1|en] x\n[1] z\n[001|ru] y",
    b"SCR 0\n1\n[123456789|en] x", b"SCR 0\n1\n[1|ja] x", b"SCR 0\n1\n[1|ru] x",
    b"SCR 1\n1\n[1|en] x\\t", b"SCR 1\n1\n[1|en] bad\rrow", b"SCR 0\n100001\n[1|en] x",
])
def test_reject_bad_headers_counts_and_ambiguity(raw):
    with pytest.raises(FormatError):
        _FORMAT.parse(raw, _EN)


def test_config_snapshot_and_foreign_key():
    doc = _FORMAT.parse(_RAW, _JA)
    for invalid in [None, {}, dict(_JA, encoding="utf-8"), dict(_JA, source_language="jp")]:
        with pytest.raises(FormatError):
            _FORMAT.parse(_RAW, invalid)
    for changed in [replace(doc, units=doc.units[::-1]), replace(doc, state=None),
                    replace(doc, raw=_RAW + b"\r\n"), replace(doc, format_id="other")]:
        with pytest.raises(FormatError):
            _FORMAT.render(changed, {}, _JA)
    with pytest.raises(FormatError):
        _FORMAT.render(doc, {}, _EN)
    with pytest.raises(FormatError):
        _FORMAT.render(doc, {"mlt-000000ff": "No Japanese source here"}, _JA)
