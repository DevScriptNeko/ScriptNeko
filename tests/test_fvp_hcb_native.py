# SPDX-License-Identifier: GPL-3.0-only
"""Owned synthetic bytecode; edition constants are scoped to each fixture."""

from dataclasses import replace
from hashlib import sha256
from struct import pack, pack_into

import pytest

from plugins.vn_fvp_plain import hcb_complete as native
from scriptneko.sdk import FormatError


def fixture(
    monkeypatch,
    a="Owned~sample and tail.",
    b="Owned sample",
    flags=b"\x08\x08\x08",
    branch=False,
    direct=False,
):
    def call(n):
        return b"\x02" + pack("<I", n)

    def text(s):
        value = s.encode("cp932")
        return bytes((14, len(value) + 1)) + value + b"\0"

    body = bytearray(4)
    actor = len(body)
    body += b"\x01\x03\0"
    label = len(body)
    body += text("Owned Actor") + b"\x08"
    slot = len(body) + 1
    body += call(0) + b"\4"
    name = len(body)
    body += b"\x01\x02\0\4"
    pack_into("<I", body, slot, name)
    first = len(body)
    body += b"\x01\x04\0\4"
    second = len(body)
    body += b"\x01\x04\0\4"
    entry = len(body)
    body += b"\x01\0\0" + call(actor)
    if direct:
        body += b"\x0c\1"
    site = len(body)
    body += text(a) + (b"\3" + pack("<H", 123) if direct else flags + call(first))
    mirror = None
    if b is not None:
        mirror = len(body)
        body += text(b) + flags + call(second)
    body += b"\4"
    if branch:
        body += b"\7" + pack("<I", mirror)
    end = len(body)
    tail = pack("<I", entry) + b"owned-native-tail"
    pack_into("<I", body, 0, end)
    cfg = dict(
        variant=native.VARIANT,
        original_code_end=end,
        tail_sha256=sha256(tail).hexdigest(),
        first_call=first,
        second_call=second,
        name_call=name,
        speaker_sites=[[actor, label]],
    )
    monkeypatch.setattr(
        native, "EDITION", (end, first, second, name, cfg["tail_sha256"])
    )
    monkeypatch.setattr(native, "UI", ())
    return bytes(body) + tail, cfg, site, mirror


def test_prefix_cutoff_flags_and_native_actor_are_stable(monkeypatch):
    raw, cfg, first, second = fixture(monkeypatch, flags=b"\x0c\x03\x19\x08\x08")
    codec = native.HcbNativeMessages()
    doc = codec.parse(raw, cfg)
    (unit,) = doc.units
    assert unit.speaker == "Owned Actor" and native.END in unit.source
    assert codec.render(doc, {}, cfg) == raw
    target = unit.source.replace("Owned", "New").replace("sample", "words")
    out = codec.render(doc, {unit.key: target}, cfg)
    (fresh,) = codec.parse(out, cfg).units
    assert (fresh.key, fresh.source, fresh.speaker) == (unit.key, target, unit.speaker)
    row = doc.state.operands[0]
    assert out[row.first_end : row.second] == raw[row.first_end : row.second]
    assert out[row.second_end : row.after] == raw[row.second_end : row.after]
    assert out[first] == out[second] == 6
    new_end = int.from_bytes(out[:4], "little")
    assert out[new_end:] == raw[cfg["original_code_end"] :]


def test_opaque_native_word_cannot_change_or_move_out_of_order(monkeypatch):
    raw, cfg, _, _ = fixture(
        monkeypatch, a="Owned 100% sample.", b="Owned 100% sample."
    )
    codec = native.HcbNativeMessages()
    doc = codec.parse(raw, cfg)
    (unit,) = doc.units
    assert "[[C000:100%]]" in unit.source
    good = unit.source.replace("Owned", "New")
    assert (
        codec.parse(codec.render(doc, {unit.key: good}, cfg), cfg).units[0].source
        == good
    )
    for bad in (
        good.replace("100%", "90%"),
        good.replace("[[C000:100%]]", ""),
        good + "%s",
    ):
        with pytest.raises(FormatError):
            codec.render(doc, {unit.key: bad}, cfg)


def test_ruby_content_edit_preserves_native_delimiters(monkeypatch):
    raw, cfg, _, _ = fixture(monkeypatch, a="[reading|word] sample~tail", b=None)
    codec = native.HcbNativeMessages()
    doc = codec.parse(raw, cfg)
    (unit,) = doc.units
    assert "[[R000]]reading[[B000]]word[[E000]]" in unit.source
    target = unit.source.replace("reading", "phonetic").replace("word", "base")
    out = codec.render(doc, {unit.key: target}, cfg)
    assert b"[phonetic|base]" in out
    assert codec.parse(out, cfg).units[0].source == target
    with pytest.raises(FormatError):
        codec.render(doc, {unit.key: target.replace("[[B000]]", "")}, cfg)


def test_branch_into_second_copy_uses_independent_native_operands(monkeypatch):
    raw, cfg, first, second = fixture(monkeypatch, branch=True)
    codec = native.HcbNativeMessages()
    doc = codec.parse(raw, cfg)
    assert len(doc.units) == 2 and [r.first for r in doc.state.operands] == [
        first,
        second,
    ]
    out = codec.render(
        doc, {u.key: u.source.replace("Owned", "New") for u in doc.units}, cfg
    )
    assert len(codec.parse(out, cfg).units) == 2


def test_snapshot_types_encoding_and_controls_are_strict(monkeypatch):
    raw, cfg, _, _ = fixture(monkeypatch)
    codec = native.HcbNativeMessages()
    doc = codec.parse(raw, cfg)
    (unit,) = doc.units
    for bad in (
        replace(doc, api_version=True),
        replace(doc, units=(replace(unit, order=False),)),
        replace(doc, state=replace(doc.state, digest=b"forged")),
    ):
        with pytest.raises(FormatError):
            codec.render(bad, {}, cfg)
    for target in (
        unit.source + "😀",
        unit.source.replace(native.END, ""),
        "X" * 255 + "".join(native.TOKEN.findall(unit.source)),
    ):
        with pytest.raises(FormatError):
            codec.render(doc, {unit.key: target}, cfg)


def test_direct_textprint_uses_last_argument_and_short_fixed_window(monkeypatch):
    raw, cfg, site, _ = fixture(monkeypatch, a="?", b=None, direct=True)
    codec = native.HcbNativeMessages()
    doc = codec.parse(raw, cfg)
    (unit,) = doc.units
    assert doc.state.operands[0].kind == "native-ui"
    out = codec.render(doc, {unit.key: "!"}, cfg)
    assert len(out) == len(raw) and out[site : site + 4] == b"\x0e\2!\0"
    assert codec.parse(out, cfg).units[0].source == "!"
    with pytest.raises(FormatError):
        codec.render(doc, {unit.key: "Long"}, cfg)
