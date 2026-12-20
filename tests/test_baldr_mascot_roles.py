# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic NeXAS tables. Does not read an installed game."""

from dataclasses import replace
from struct import pack

import pytest

from plugins.vn_nexas_baldr_rows.plugin import MascotTable, Table
from scriptneko.sdk import FormatError


CFG = {"table": "mascotmessage.dat"}


def sample():
    data = bytearray(pack("<II", 1, 1))
    for label in ("Rain", "Nanoha", "Chinatsu", "Aki", "Makoto", "Sora", "Noi", "Sizeru"):
        data.extend(b"Menu option\0" * 73)
        for i in range(1, 51):
            data.extend(f"@V{label}_Mascot_{i:02d}@r@@Sample\0".encode("ascii"))
    return bytes(data)


def test_native_mascot_roles_only_survive_edits_of_tagged_rows():
    fmt = MascotTable()
    data = sample()
    doc = fmt.parse(data, CFG)
    assert fmt.render(doc, {}, CFG) == data
    assert len(doc.units) == 984
    assert sum(bool(u.speaker) for u in doc.units) == 400
    assert doc.units[72].speaker is None and doc.units[73].speaker == "Rain"
    assert doc.units[-1].speaker == "Sizeru"
    assert all(not u.speaker for u in Table().parse(data, CFG).units)
    edits = {u.key: u.source.replace("Sample", "Revised line") for u in doc.units if u.speaker}
    changed = fmt.render(doc, edits, CFG)
    assert changed != data
    expected = [(edits.get(u.key, u.source), u.speaker) for u in doc.units]
    assert [(u.source, u.speaker) for u in fmt.parse(changed, CFG).units] == expected


def test_mascot_roles_reject_wrong_tag_order_or_forged_snapshot():
    fmt = MascotTable()
    data = sample()
    doc = fmt.parse(data, CFG)
    for wrong in (
        data.replace(b"@VRain_", b"@VSora_", 1),
        data.replace(b"_01@", b"_02@", 1),
        data.replace(b"Menu option\0", b"", 1),
        data.replace(b"@VSizeru_", b"@VShizel_", 1),
    ):
        with pytest.raises(FormatError):
            fmt.parse(wrong, CFG)
    with pytest.raises(FormatError):
        fmt.render(doc, {doc.units[73].key: "No cue"}, CFG)
    with pytest.raises(FormatError):
        fmt.render(replace(doc, units=doc.units[:-1] + (replace(doc.units[-1], speaker="Other"),)), {}, CFG)
    with pytest.raises(FormatError):
        fmt.parse(data, {"table": "system.dat"})


def test_mascot_roles_require_leading_markers_and_preserve_unvoiced_slots():
    fmt = MascotTable()
    data = sample()
    doc = fmt.parse(data, CFG)
    tagged = doc.units[73]
    marker = tagged.source.removesuffix("Sample")
    assert marker and tagged.speaker == "Rain"
    with pytest.raises(FormatError):
        fmt.render(doc, {tagged.key: "Text before " + marker + "end"}, CFG)
    with pytest.raises(FormatError):
        fmt.render(doc, {doc.units[0].key: marker + "Unvoiced"}, CFG)
    changed = fmt.render(doc, {doc.units[0].key: "Alternate text"}, CFG)
    new = fmt.parse(changed, CFG)
    assert new.units[0].source == "Alternate text"
    assert new.units[0].speaker is None
    assert new.units[1:] == doc.units[1:]


def test_manual_role_recipe_reuses_extended_pac_rules_and_keeps_movie_choice():
    import json
    from pathlib import Path
    from scriptneko.game_assets.catalog import read_profile_catalog
    from scriptneko.game_assets.profile_bundle import read_profile_bundle

    folder = Path(__file__).resolve().parents[1] / "plugins/games/steam-741140-baldr-sky/main"
    manifest = json.loads((folder / "plugin.json").read_bytes())
    profiles = {p.version: p for p in read_profile_bundle(folder, manifest)}
    role = profiles["1.15.0"]
    earlier = profiles["1.14.0"]
    catalog = read_profile_catalog({"path": folder, "manifest": manifest})
    assert role.profile_id in catalog
    assert len(role.sources) == len(earlier.sources) == 11
    changed = []
    for current, original in zip(role.sources, earlier.sources, strict=True):
        assert replace(current, rules=original.rules) == original
        for now, old in zip(current.rules, original.rules, strict=True):
            if now != old:
                assert replace(now, codec=old.codec) == old
                assert replace(now.codec, codec_id=old.codec.codec_id) == old.codec
                changed.append((current.name, now.codec.codec_id, now.codec.config["table"]))
    assert changed == [("Config.pac", MascotTable.format_id, "mascotmessage.dat")]
    entries = json.loads((folder / "profile-catalog.json").read_bytes())["profiles"]
    entry, = [e for e in entries if e["profile_id"] == role.profile_id]
    assert entry["superseded_for_detection_by"]["profile_id"] == profiles["1.8.0"].profile_id
    assert entry["superseded_for_detection_by"]["version"] == "1.8.0"
