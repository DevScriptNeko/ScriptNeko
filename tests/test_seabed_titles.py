"""Owned SeaBed language branches, readonly macros and native title quoting."""

from dataclasses import replace
from hashlib import sha256
from struct import pack

import pytest

from scriptneko.sdk import FormatError
from plugins.vn_kirikiri import seabed_titles as mod
from plugins.vn_kirikiri.seabed_textasset import BRANCHES


def field(raw):
    return pack("<I", len(raw)) + raw + bytes(-len(raw) % 4)


def native(text, name="Owned"):
    return field(name.encode()) + field(b"\xff\xfe" + text.encode("utf-16-le"))


def owned_text():
    return (
        '[fbfstoretitle eng="Owned title" jp="Opaque title" chs="Opaque other"]\r\n'
        + BRANCHES[0]
        + "\r\nOwned story.[lr]\r\n"
        + BRANCHES[1]
        + "\r\nOpaque one\r\n"
        + BRANCHES[2]
        + "\r\nOpaque two\r\n"
        + BRANCHES[3]
        + "\r\nOpaque three\r\n"
        + BRANCHES[4]
        + "\r\nOpaque four\r\n"
        + BRANCHES[5]
        + "\r\n"
    )


def test_story_title_and_alternate_native_quote_delimiter_roundtrip():
    codec = mod.SeaBedEnglishTitles()
    cfg = {"variant": mod.VARIANT}
    raw = native(owned_text())
    doc = codec.parse(raw, cfg)
    assert len(doc.units) == 2 and [u.order for u in doc.units] == [0, 1]
    assert codec.render(doc, {}, cfg) == raw
    targets = {
        doc.units[0].key: "Changed story.",
        doc.units[1].key: 'Changed "title" \U0001f408',
    }
    edited = codec.render(doc, targets, cfg)
    fresh = codec.parse(edited, cfg)
    assert {u.key: u.source for u in fresh.units} == targets
    text = edited.decode("utf-16-le", errors="ignore")
    assert "eng='Changed \"title\" \U0001f408'" in text
    assert 'jp="Opaque title" chs="Opaque other"' in text
    assert all(u.speaker is None for u in fresh.units)


@pytest.mark.parametrize(
    "target",
    [
        "Bad [jump]",
        'Bad\\"escape',
        "Bad %value",
        "Bad &expression",
        "Both \"quotes\" and 'apostrophe'",
        " newline\n",
        " edge space ",
    ],
)
def test_native_title_controls_cannot_be_injected(target):
    codec = mod.SeaBedEnglishTitles()
    cfg = {"variant": mod.VARIANT}
    doc = codec.parse(native(owned_text()), cfg)
    title = next(u for u in doc.units if u.key.startswith("ui-title-"))
    with pytest.raises(FormatError):
        codec.render(doc, {title.key: target}, cfg)


def test_code_only_unknown_block_stays_readonly_and_macro_context_frozen(monkeypatch):
    codec = mod.SeaBedEnglishTitles()
    cfg = {"variant": mod.VARIANT}
    raw = native("[iscript]\nOwned nonexecuted code without closing block\n")
    doc = codec.parse(raw, cfg)
    assert doc.units == () and codec.render(doc, {}, cfg) == raw
    macro = native(
        '@macro name="fbfstoretitle"\n@eval exp="f.owned=mp.eng"\n@endmacro\n',
        "FBFMacro",
    )
    monkeypatch.setattr(mod, "MACRO_SHA256", sha256(macro).hexdigest())
    assert codec.parse(macro, cfg).units == ()
    with pytest.raises(FormatError):
        codec.parse(
            macro.replace("owned".encode("utf-16-le"), "other".encode("utf-16-le")), cfg
        )


def test_forged_order_and_nonliteral_title_attribute_rejected():
    codec = mod.SeaBedEnglishTitles()
    cfg = {"variant": mod.VARIANT}
    doc = codec.parse(native(owned_text()), cfg)
    bad = replace(doc, units=(replace(doc.units[0], order=False),) + doc.units[1:])
    with pytest.raises(FormatError):
        codec.render(bad, {}, cfg)
    with pytest.raises(FormatError):
        codec.parse(native('[fbfstoretitle eng=mp.eng jp="Opaque"]\n'), cfg)
