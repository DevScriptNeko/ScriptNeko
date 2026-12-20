"""Owned explicit-English choice/UI fields, native spacing and safe controls."""

from dataclasses import replace
import pytest

from plugins.vn_tyrano_electron.english_ui import TyranoEnglishUi, CONFIG
from scriptneko.sdk import FormatError

RAW = (
    '[if exp="sf.fbflang == 0"]\r\n#owned_actor\r\n'
    'Owned line[p][glink text="Owned\u2005choice" target="*owned"]\r\n'
    '[dialog type="confirm" text="Owned\u2005question?" target="*same"]\r\n'
    '[ptext text="&dynamic" layer=1]\r\n'
    '[else]\r\n[ptext text="Other language" layer=1]\r\n[endif]\r\n'
).encode()


def test_story_choice_and_dialog_native_spacing_and_quote_roundtrip():
    codec = TyranoEnglishUi()
    doc = codec.parse(RAW, CONFIG)
    assert len(doc.units) == 3 and len(doc.state.fields) == 2
    assert [u.source for u in doc.units] == [
        "Owned line",
        "Owned choice",
        "Owned question?",
    ]
    assert codec.render(doc, {}, CONFIG) == RAW
    targets = {u.key: 'Verified "native" 🐈 ' + u.source for u in doc.units}
    output = codec.render(doc, targets, CONFIG)
    assert b'target="*owned"' in output and b'text="&dynamic"' in output
    assert b'text="Other language"' in output
    assert "\u2005".encode() in output
    assert [u.source for u in codec.parse(output, CONFIG).units] == list(
        targets.values()
    )
    assert codec.parse(output, CONFIG).units[0].speaker == "owned_actor"


@pytest.mark.parametrize(
    "value",
    [
        "&expression",
        "%macro",
        "<html>",
        "[jump]",
        "#lossy",
        "undefined",
        "both\"and'quotes",
        "bad\ud800",
    ],
)
def test_native_field_injections_and_nonrepresentable_values_rejected(value):
    codec = TyranoEnglishUi()
    doc = codec.parse(RAW, CONFIG)
    with pytest.raises(FormatError):
        codec.render(doc, {doc.state.fields[0].key: value}, CONFIG)


def test_original_native_opaque_tail_and_snapshot_retained():
    codec = TyranoEnglishUi()
    raw = RAW.replace(b"Owned line[p]", b"Owned line[p]\r\n[unfinished\r\n")
    doc = codec.parse(raw, CONFIG)
    assert len(doc.state.story.state.tails) == 1
    changed = codec.render(
        doc, {u.key: "Changed " + u.source for u in doc.units}, CONFIG
    )
    assert b"\r\n[unfinished\r\n" in changed
    with pytest.raises(FormatError):
        codec.render(replace(doc, state=replace(doc.state, fields=())), {}, CONFIG)


def test_sdk_unchanged_units_cannot_replace_choice_destination(tmp_path):
    from plugins.vn_tyrano_electron.archive import AsarArchiveCodec, VARIANT as ASAR
    from tests.test_rewrite_tyrano_asar import fixture
    from tests.test_profile_literal_canonical_guards import verify_guard

    changed = RAW.replace(b'target="*owned"', b'target="*other"')
    verify_guard(
        tmp_path,
        AsarArchiveCodec(),
        {"variant": ASAR},
        TyranoEnglishUi(),
        CONFIG,
        RAW,
        changed,
        bytes(fixture([("owned.ks", RAW)])),
    )


def test_mutating_literal_map_is_frozen_or_refused():
    from collections.abc import Mapping

    codec = TyranoEnglishUi()
    doc = codec.parse(RAW, CONFIG)
    key = doc.units[-1].key

    class Duplicate(Mapping):
        def __len__(self):
            return 1

        def __iter__(self):
            return iter((key,))

        def __getitem__(self, _key):
            return "Not consulted after capture"

        def items(self):
            return [(key, "Owned safe field"), (key, "&expression")]

    with pytest.raises(FormatError):
        codec.render(doc, Duplicate(), CONFIG)


def test_non_native_unicode_argument_separators_do_not_create_ui_fields():
    codec = TyranoEnglishUi()
    raw = (
        '[if exp="sf.fbflang == 0"]\n'
        '[ptext\u2005text="Not a native argument token"]\n[endif]\n'
    ).encode()
    assert codec.parse(raw, CONFIG).state.fields == ()
