"""Owned dropped-token-tail cases; malformed game code is never repaired."""

from dataclasses import replace
import pytest

from plugins.vn_tyrano_electron.native_lines import TyranoNativeLines, CONFIG
from plugins.vn_tyrano_electron.scenario import TyranoScenario
from scriptneko.sdk import FormatError

RAW = (
    b'[if exp="sf.fbflang == 0"]\r\n#owned_actor\r\n'
    b"Owned line[p]\r\n[s_wait time=10\r\n"
    b'Owned second line[p]\r\n[[chara_part name="owned"]\r\n[endif]\r\n'
)


def test_native_tail_preserved_while_all_complete_literals_edit():
    codec = TyranoNativeLines()
    doc = codec.parse(RAW, CONFIG)
    assert len(doc.units) == 2 and len(doc.state.tails) == 2
    assert all(unit.speaker == "owned_actor" for unit in doc.units)
    assert codec.render(doc, {}, CONFIG) == RAW
    output = codec.render(
        doc, {u.key: "Verified 🐈 " + u.source for u in doc.units}, CONFIG
    )
    fresh = codec.parse(output, CONFIG)
    assert [u.source for u in fresh.units] == [
        "Verified 🐈 " + u.source for u in doc.units
    ]
    assert [t[3] for t in fresh.state.tails] == [t[3] for t in doc.state.tails]
    with pytest.raises(FormatError):
        TyranoScenario().parse(
            RAW,
            {
                "variant": "tyrano5-ks-utf8-literals-v1",
                "language": "fbflang-0-explicit",
            },
        )


def test_dropped_tail_source_snapshot_commands_and_controls_remain_guarded():
    codec = TyranoNativeLines()
    doc = codec.parse(RAW, CONFIG)
    with pytest.raises(FormatError):
        codec.render(replace(doc, state=replace(doc.state, tails=())), {}, CONFIG)
    with pytest.raises(FormatError):
        codec.render(doc, {doc.units[0].key: "[jump storage=bad]"}, CONFIG)
    with pytest.raises(FormatError):
        codec.parse(RAW.replace(b"[s_wait time=10", b"[s_wait\x00 time=10"), CONFIG)
    with pytest.raises(FormatError):
        codec.parse(
            b'[if exp="sf.fbflang == 0"]\n[else]\n[elsif exp="true"]\n[endif]', CONFIG
        )


def test_code_blocks_and_comments_are_not_native_dropped_tokens():
    codec = TyranoNativeLines()
    raw = (
        b"[iscript]\nvar a = [\n[endscript]\n/*\n[unfinished\n*/\n"
        b'[if exp="sf.fbflang == 0"]\nOwned visible[p]\n[endif]\n'
    )
    doc = codec.parse(raw, CONFIG)
    assert len(doc.units) == 1 and doc.state.tails == ()
    output = codec.render(doc, {doc.units[0].key: "Changed visible"}, CONFIG)
    assert output == raw.replace(b"Owned visible", b"Changed visible")


@pytest.mark.parametrize("native", [False, True])
def test_sdk_ignored_code_or_dropped_tail_mutation_rejected(tmp_path, native):
    from plugins.vn_tyrano_electron.archive import AsarArchiveCodec, VARIANT as ASAR
    from plugins.vn_tyrano_electron.native_lines import LEGACY
    from tests.test_rewrite_tyrano_asar import fixture
    from tests.test_profile_literal_canonical_guards import verify_guard

    if native:
        codec, cfg = TyranoNativeLines(), CONFIG
        original = RAW
        changed = original.replace(b"[s_wait time=10", b"[s_wait time=11")
    else:
        codec, cfg = TyranoScenario(), LEGACY
        original = (
            b"[iscript]\nvar opaque = 10;\n[endscript]\n"
            b'[if exp="sf.fbflang == 0"]\nOwned line[p]\n[endif]\n'
        )
        changed = original.replace(b"opaque = 10", b"opaque = 11")
    verify_guard(
        tmp_path,
        AsarArchiveCodec(),
        {"variant": ASAR},
        codec,
        cfg,
        original,
        changed,
        bytes(fixture([("owned.ks", original)])),
    )
