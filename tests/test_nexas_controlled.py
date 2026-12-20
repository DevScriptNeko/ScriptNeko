# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from struct import pack

import pytest

from plugins.vn_nexas.controlled import (
    NexasControlledDialogue,
    VARIANT,
    TOKEN,
    decode_target,
    project,
)
from plugins.vn_nexas.scenario import NexasDialogue, VARIANT as LEGACY
from scriptneko.sdk import FormatError
from scriptneko.game_assets.registry import validate_configuration
from tests.test_nexas_native import script

CFG = {"variant": VARIANT}


def test_native_ruby_escape_packet_and_adjoining_digits_roundtrip_exactly():
    value = b"@v12345678@s00032018 Owned \x1b text @rbase@reading@ @k"
    raw = script(value)
    codec = NexasControlledDialogue()
    doc = codec.parse(raw, CFG)
    (unit,) = doc.units
    assert unit.speaker == "Owned actor"
    assert "@s0003]]2018" in unit.source and ":1B20]]" in unit.source
    assert "[[NXB" in unit.source and "[[NXR" in unit.source and "[[NXE" in unit.source
    assert not NexasDialogue().parse(raw, {"variant": LEGACY}).units
    assert codec.render(doc, {}, CFG) == raw
    target = (
        unit.source.replace("Owned", "Different length")
        .replace("base", "surface")
        .replace("reading", "phonetic")
    )
    output = codec.render(doc, {unit.key: target}, CFG)
    native = decode_target(target, unit.source, doc.state.fields[0].controls)
    assert output == script(native)
    assert codec.parse(output, CFG).units[0].source == target


@pytest.mark.parametrize(
    "value",
    [
        b"@n123 Owned",
        b"@s00032018 Owned",
        b"@h1234 Owned",
        b"@w010 Owned",
        b"@g" + "字 Owned".encode("cp932"),
        b"@mOpaque Owned",
    ],
)
def test_original_typed_or_opaque_packets_stay_native_and_ordered(value):
    codec = NexasControlledDialogue()
    raw = script(value)
    doc = codec.parse(raw, CFG)
    (unit,) = doc.units
    target = unit.source.replace("Owned", "Changed")
    assert (
        codec.parse(codec.render(doc, {unit.key: target}, CFG), CFG).units[0].source
        == target
    )
    token = TOKEN.search(unit.source)[0]
    with pytest.raises(FormatError):
        codec.render(doc, {unit.key: target.replace(token, "")}, CFG)


def test_unclosed_ruby_unknown_escape_and_control_only_operands_are_not_guessed():
    codec = NexasControlledDialogue()
    for value in (b"@rbase@reading", b"Owned\x1bX text", b"@k@n", b"@mOpaque"):
        raw = script(value)
        doc = codec.parse(raw, CFG)
        assert not doc.units and codec.render(doc, {}, CFG) == raw


def test_snapshot_types_cp932_and_control_insertion_are_rejected():
    codec = NexasControlledDialogue()
    raw = script()
    doc = codec.parse(raw, CFG)
    (unit,) = doc.units
    for bad in (
        replace(doc, api_version=True),
        replace(doc, units=(replace(unit, order=False),)),
        replace(doc, state=replace(doc.state, digest=b"forged")),
    ):
        with pytest.raises(FormatError):
            codec.render(bad, {}, CFG)
    for target in (
        unit.source + "😀",
        unit.source + "@nInjected",
        unit.source + "\x1b ",
        unit.source + "[[NXbad]]",
    ):
        with pytest.raises(FormatError):
            codec.render(doc, {unit.key: target}, CFG)


def test_shared_native_string_reference_remains_outside_selection():
    raw = script()
    count = int.from_bytes(raw[:4], "little")
    code = raw[4 : 4 + count * 8]
    doubled = pack("<I", count * 2) + code + code + raw[4 + count * 8 :]
    codec = NexasControlledDialogue()
    assert not codec.parse(doubled, CFG).units


def test_lossless_projection_does_not_name_unknown_escape_packet_semantics():
    value = "Owned\x1b text @rbase@reading@"
    projected, controls = project(value)
    assert decode_target(projected, projected, controls) == value.encode("cp932")
    assert [v for token, v in controls if token.startswith("[[NXS")] == ["\x1b "]


def test_native_voice_suffix_witness_is_independent_of_target_language():
    codec = NexasControlledDialogue()
    cfg = {"variant": VARIANT, "voice_suffix_ids": ["12345678a"]}
    assert codec.validate_config(cfg) is None
    assert validate_configuration(codec, cfg) is None
    raw = script(("@v12345678a日本語@nOwned").encode("cp932"))
    doc = codec.parse(raw, cfg)
    (unit,) = doc.units
    assert "@v12345678a]]" in unit.source
    target = unit.source.replace("日本語", "English")
    out = codec.render(doc, {unit.key: target}, cfg)
    assert codec.parse(out, cfg).units[0].source == target
    assert b"@v12345678aEnglish" in out
    other = codec.parse(script(b"@v87654321aBody"), cfg)
    assert "@v87654321]]aBody" in other.units[0].source
    for bad in (["12345678a", "12345678a"], ["bad"], ["87654321b", "12345678a"]):
        with pytest.raises(FormatError):
            codec.validate_config({"variant": VARIANT, "voice_suffix_ids": bad})
