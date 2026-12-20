"""Owned native UI fixtures and protocol/metadata protection."""

from dataclasses import replace
from struct import pack
import pytest
from plugins.vn_unity_container.please_happy_ui import *
from plugins.vn_unity_container.corpse_factory import packed
from scriptneko.sdk import FormatError


def table(body):
    return packed("DefaultUI") + packed(body)


def test_managed_native_newline_token_preserves_the_following_word_and_metadata():
    raw = table(
        "; retained comment\r\nOwned.Key: Owned \\nAny word <b>text</b>\r\nExpression: {immutable_expression}\r\n"
    )
    codec = PleaseHappyManagedText()
    cfg = {"variant": MANAGED_VARIANT}
    d = codec.parse(raw, cfg)
    assert len(d.units) == 3 and d.units[1].source == "Any word"
    assert codec.render(d, {}, cfg) == raw
    out = codec.render(d, {u.key: "Verified " + u.source for u in d.units}, cfg)
    fresh = codec.parse(out, cfg)
    assert [(u.key, u.source) for u in fresh.units] == [
        (u.key, "Verified " + u.source) for u in d.units
    ]
    assert b"Owned.Key: " in out and b"\\nVerified Any word" in out
    assert b"{immutable_expression}" in out and b"; retained comment\r\n" in out
    assert b"<b>" in out and b"</b>" in out
    with pytest.raises(FormatError):
        codec.render(d, {d.units[0].key: "<b>invented</b>"}, cfg)
    with pytest.raises(FormatError):
        codec.render(replace(d, raw=d.raw.replace(b"Owned.Key", b"Other.Key")), {}, cfg)


def initial(value, script=871, tail=0):
    # Native object header, Graphic with empty cull event, and exact FontData.
    return (
        bytes(12)
        + pack("<Iiq", 1, 1, script)
        + packed("")
        + bytes(56)
        + (bytes(56) if script == 871 else b"")
        + packed(value)
        + bytes(tail)
    )


def test_native_initial_ui_macros_and_style_survive_all_target_edits():
    raw = initial("Owned ${APP_VERSION}~owned-git-${BUILD_HASH} \\nAny word")
    codec = PleaseHappyInitialText()
    cfg = {"variant": INITIAL_VARIANT}
    d = codec.parse(raw, cfg)
    assert codec.render(d, {}, cfg) == raw
    out = codec.render(d, {u.key: "Verified " + u.source for u in d.units}, cfg)
    assert b"${APP_VERSION}~owned-git-${BUILD_HASH}" in out
    assert b"\\nVerified Any word" in out
    with pytest.raises(FormatError):
        codec.render(replace(d, state=()), {}, cfg)
    with pytest.raises(FormatError):
        codec.parse(initial("Owned", script=870), cfg)
    with pytest.raises(FormatError):
        codec.parse(initial("Owned", tail=4), cfg)


@pytest.mark.parametrize("script,tail", [(2191, 408), (2044, 516)])
def test_exact_reviewed_tmp_layouts(script, tail):
    c = PleaseHappyInitialText()
    cfg = {"variant": INITIAL_VARIANT}
    raw = initial("Owned label", script, tail)
    d = c.parse(raw, cfg)
    out = c.render(d, {d.units[0].key: "Verified label"}, cfg)
    assert c.parse(out, cfg).units[0].source == "Verified label"
