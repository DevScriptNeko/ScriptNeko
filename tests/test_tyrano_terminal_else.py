"""Owned native empty duplicate-else behavior; commands are never removed."""

from dataclasses import replace
import pytest

from plugins.vn_tyrano_electron.terminal_else import TyranoTerminalElseUi, CONFIG
from plugins.vn_tyrano_electron.english_ui import TyranoEnglishUi, CONFIG as UI
from scriptneko.sdk import FormatError

RAW = (
    '[if exp="sf.fbflang == 0"]\r\n'
    '[ptext text="Owned\u2005English" layer=0]\r\n'
    '[else]\r\n[ptext text="Other language" layer=0][else]\r\n[endif]\r\n'
).encode()


def test_empty_terminal_else_has_exact_noop_and_literal_only_roundtrip():
    codec = TyranoTerminalElseUi()
    with pytest.raises(FormatError):
        TyranoEnglishUi().parse(RAW, UI)
    doc = codec.parse(RAW, CONFIG)
    assert len(doc.units) == 1 and len(doc.state.terminals) == 1
    assert codec.render(doc, {}, CONFIG) == RAW
    output = codec.render(doc, {doc.units[0].key: 'Verified "native" 🐈 field'}, CONFIG)
    assert b"][else]\r\n[endif]" in output
    assert b'text="Other language"' in output
    assert codec.parse(output, CONFIG).units[0].source == 'Verified "native" 🐈 field'
    with pytest.raises(FormatError):
        codec.render(replace(doc, state=replace(doc.state, terminals=())), {}, CONFIG)


@pytest.mark.parametrize(
    "raw",
    [
        RAW.replace(b"][else]\r\n[endif]", b"][else]Hidden body\r\n[endif]"),
        RAW.replace(b"][else]\r\n[endif]", b'][elsif exp="true"]\r\n[endif]'),
    ],
)
def test_nonempty_or_non_else_post_else_arms_remain_rejected(raw):
    with pytest.raises(FormatError):
        TyranoTerminalElseUi().parse(raw, CONFIG)


def test_sdk_ignored_duplicate_marker_cannot_be_replaced(tmp_path):
    from plugins.vn_tyrano_electron.archive import AsarArchiveCodec, VARIANT as ASAR
    from tests.test_rewrite_tyrano_asar import fixture
    from tests.test_profile_literal_canonical_guards import verify_guard

    changed = RAW.replace(b"][else]\r\n[endif]", b"]      \r\n[endif]")
    verify_guard(
        tmp_path,
        AsarArchiveCodec(),
        {"variant": ASAR},
        TyranoTerminalElseUi(),
        CONFIG,
        RAW,
        changed,
        bytes(fixture([("owned.ks", RAW)])),
    )
