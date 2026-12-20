"""Owned native controls and non-evaluating Ruby/JSON literal bridge."""

from dataclasses import replace
import zlib
import pytest

from plugins.vn_oneshot_po.complete_text import (
    CompleteEnglishProjection,
    CONFIG,
    encode,
    native_literal,
    quote,
    controls,
    split_text,
)
from scriptneko.sdk import FormatError
from plugins.vn_oneshot_po.speaker_names import EnglishNamedSpeakers


def view(body="[Owned \\p \\n line \\c[2]word\\.\\@owned_face]"):
    prefix = "@owned_face "
    suffix = ""
    key = f"{zlib.crc32((prefix+body).encode()):08x}"
    return encode([[key, prefix, body, suffix, ["owned_face", "owned_face"], None]])


def test_complete_control_literals_and_target_roundtrip():
    codec = CompleteEnglishProjection()
    raw = view()
    doc = codec.parse(raw, CONFIG)
    unit = doc.units[0]
    value = unit.source.replace("Owned", "Verified 🐈").replace("line", "translated")
    assert codec.render(doc, {}, CONFIG) == raw
    after = codec.parse(codec.render(doc, {unit.key: value}, CONFIG), CONFIG)
    assert after.units[0].target == value and after.units[0].source == unit.source
    assert after.units[0].speaker == "owned_face"


@pytest.mark.parametrize(
    "raw",
    [
        b'"#{owned}"',
        b'"#$owned"',
        b'"#@owned"',
        b'"Owned"; system("bad")',
        b'"\\ud83d\\udc08"',
        b'"\\x41"',
    ],
)
def test_executable_or_mismatched_literal_grammars_are_rejected(raw):
    with pytest.raises(FormatError):
        native_literal(raw)


def test_safe_unicode_quotes_backslashes_and_hash_encoder():
    for value in ['Owned "quote" 🐈', "Owned # literal", "Owned \\n control"]:
        encoded = quote(value)
        assert native_literal(encoded) == value
        if "#" in value:
            assert b"\\u0023" in encoded
    assert native_literal(b'"\\u0023{owned}"') == "#{owned}"


@pytest.mark.parametrize(
    "change",
    [
        lambda s: s.replace("\\p", ""),
        lambda s: s.replace("\\c[2]", "\\c[3]"),
        lambda s: s + "\\v[19]",
        lambda s: s.lstrip("["),
        lambda s: s.replace("\\n", "\\q"),
    ],
)
def test_controls_renderer_flags_and_portrait_operands_are_immutable(change):
    codec = CompleteEnglishProjection()
    doc = codec.parse(view(), CONFIG)
    with pytest.raises(FormatError):
        codec.render(doc, {doc.units[0].key: change(doc.units[0].source)}, CONFIG)


def test_snapshot_and_transport_metadata_preserved():
    assert split_text("$  Owned document  ") == ("$  ", "Owned document", "  ")
    codec = CompleteEnglishProjection()
    doc = codec.parse(view(), CONFIG)
    with pytest.raises(FormatError):
        codec.render(replace(doc, state=replace(doc.state, rows=())), {}, CONFIG)
    assert controls("\\\\lOwned \\\\rtext\\\\n") == ("\\\\l", "\\\\r", "\\\\n")


def test_inline_portrait_splits_with_native_ids_and_partial_targets():
    body = "Owned first.\\@Second_face Owned second."
    prefix = "@owned_face "
    key = f"{zlib.crc32((prefix+body).encode()):08x}"
    raw = encode([[key, prefix, body, "", ["owned_face", "Second_face"], None]])
    codec = CompleteEnglishProjection()
    doc = codec.parse(raw, CONFIG)
    assert [u.speaker for u in doc.units] == ["owned_face", "Second_face"]
    assert [u.source for u in doc.units] == ["Owned first.", "Owned second."]
    changed = codec.render(doc, {doc.units[1].key: "Translated second."}, CONFIG)
    fresh = codec.parse(changed, CONFIG)
    assert fresh.units[0].target is None
    assert fresh.units[1].target == "Translated second."
    restored = codec.parse(
        codec.render(fresh, {fresh.units[1].key: None}, CONFIG), CONFIG
    )
    assert all(u.target is None for u in restored.units)
    assert codec.render(doc, {}, CONFIG) == raw


def test_inline_portrait_unknown_link_cannot_be_invented():
    body = "Owned first.\\@Second_face Owned second."
    prefix = "@owned_face "
    key = f"{zlib.crc32((prefix+body).encode()):08x}"
    codec = CompleteEnglishProjection()
    with pytest.raises(FormatError):
        codec.parse(
            encode([[key, prefix, body, "", ["owned_face", "Invented"], None]]), CONFIG
        )


def test_named_speakers_preserve_unqualified_alias_and_legacy_output():
    body = "Owned first.\\@en_eyeclosed Owned second."
    prefix = "@niko_what "
    key = f"{zlib.crc32((prefix+body).encode()):08x}"
    raw = encode([[key, prefix, body, "", ["niko_what", "en_eyeclosed"], None]])
    legacy, named = CompleteEnglishProjection(), EnglishNamedSpeakers()
    before, after = legacy.parse(raw, CONFIG), named.parse(raw, CONFIG)
    assert [unit.speaker for unit in before.units] == ["niko_what", "en_eyeclosed"]
    assert [unit.speaker for unit in after.units] == ["Niko", "en_eyeclosed"]
    targets = {after.units[1].key: "Translated second."}
    assert named.render(after, {}, CONFIG) == raw
    assert named.render(after, targets, CONFIG) == legacy.render(before, targets, CONFIG)


def test_inline_portrait_identifier_delimiter_cannot_be_merged_by_translation():
    body = "Owned first.\\@second[Owned second.]"
    prefix = "@owned_face "
    key = f"{zlib.crc32((prefix+body).encode()):08x}"
    codec = CompleteEnglishProjection()
    raw = encode([[key, prefix, body, "", ["owned_face", "second"], None]])
    doc = codec.parse(raw, CONFIG)
    assert doc.units[1].source == "Owned second.]"
    changed = codec.render(doc, {doc.units[1].key: "Translated second.]"}, CONFIG)
    assert b"\\\\@second[Translated" in changed
    assert codec.parse(changed, CONFIG).units[1].target == "Translated second.]"
