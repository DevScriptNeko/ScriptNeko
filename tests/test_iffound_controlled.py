# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from struct import pack
import pytest
from plugins.vn_unity_container.iffound_controlled import (
    IfFoundControlledEnglish,
    VARIANT,
    projection,
)
from scriptneko.sdk import FormatError


def string(text):
    data = text.encode("utf8")
    return pack("<I", len(data)) + data + b"\0" * (-len(data) % 4)


def native():
    rows = ("Hello <size=7%><sup>1</sup></size>@there", "Goodbye\r\nfriend")
    return (
        b"\0" * 28
        + string("en")
        + pack("<I", len(rows))
        + b"".join(string(row) for row in rows)
    )


def test_markup_growth_and_speaker_survive_native_row_write():
    c = IfFoundControlledEnglish()
    cfg = {"variant": VARIANT}
    raw = projection(native(), {0: "Aki"})
    d = c.parse(raw, cfg)
    assert c.render(d, {}, cfg) == raw
    target = d.units[0].source.replace("Hello", "Welcome")
    out = c.render(d, {d.units[0].key: target}, cfg)
    after = c.parse(out, cfg)
    assert after.units[0].source == target and after.units[0].speaker == "Aki"
    assert after.units[1] == d.units[1]
    with pytest.raises(FormatError):
        c.render(d, {d.units[0].key: target.replace("@", "")}, cfg)
    with pytest.raises(FormatError):
        c.render(d, {d.units[1].key: "new\ntext"}, cfg)


def test_actor_projection_snapshot_cannot_be_modified():
    c = IfFoundControlledEnglish()
    cfg = {"variant": VARIANT}
    d = c.parse(projection(native(), {0: "Aki"}), cfg)
    altered = replace(d, units=(replace(d.units[0], speaker="Other"), *d.units[1:]))
    with pytest.raises(FormatError):
        c.render(altered, {}, cfg)
