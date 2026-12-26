# SPDX-License-Identifier: GPL-3.0-only
"""Profile-free detection from synthetic native event tables, without a runtime."""
from dataclasses import replace
from io import BytesIO
import json
from zipfile import ZipFile

import pytest

from plugins.vn_moon_locale.plugin import setup as moon
from plugins.vn_yttd_mv.plugin import setup as rpg
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.context import NativePackageContext
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import FormatError, GameAssetError, PluginContext, decode_png_rgba, encode_rgba_png
from scriptneko.vn_auto.loose_moon import source_locales
from scriptneko.vn_auto.scan import scan, validate_plan
from test_moon_locale import array, integer, locale, message, number, symbol, typed


def providers(ids):
    plugin, = ids
    ctx = PluginContext(plugin)
    {"vn_moon_locale": moon, "vn_yttd_mv": rpg}[plugin](ctx)
    assets, formats = GameAssetRegistry(), FormatRegistry()
    for kind, register in (("formats", formats.register), ("archive_codecs", assets.register_archive_codec),
                           ("image_codecs", assets.register_image_codec)):
        for codec in getattr(ctx, kind).values():
            register(codec)
    assert not assets.list_profiles()
    return assets, formats


def compact(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()


def command(code, *parameters):
    return {"code": code, "indent": 0, "parameters": list(parameters)}


def mv(root, *, mz=False):
    base = root if mz else root / "www"
    for directory in ("js", "data", "img/pictures"):
        (base / directory).mkdir(parents=True)
    (base / "js" / ("rmmz_core.js" if mz else "rpg_core.js")).write_bytes(b"throw 'must not run'")
    (base / "data/System.json").write_bytes(b"{}")
    (base / "data/MapInfos.json").write_bytes(b"[null]")
    (base / "data/CommonEvents.json").write_bytes(compact([None, {
        "id": 1, "list": [command(105, 2, False), command(405, "昔々")]
    }]))
    seq = ([command(101, "Actor1", 0, 0, 2, "Name from MZ")] if mz else [
        command(356, "NameBoxSet ルナ"), command(101, "Actor1", 0, 0, 2)
    ])
    seq += [command(401, r"やあ\!"), command(401, "こんにちは"),
            command(102, ["はい", "いいえ"], -1, 0, 2, 0), command(402, 0, "はい"),
            command(402, 1, "いいえ"), command(404), command(355, "throw 'must not run'")]
    (base / "data/Map001.json").write_bytes(compact({
        "events": [None, {"id": 1, "pages": [{"list": seq}]}]
    }))
    (base / "img/pictures/Scene.png").write_bytes(encode_rgba_png(1, 1, b"\x10\x20\x30\xff"))
    (base / "img/pictures/Other.rpgmvp").write_bytes(b"untouched")
    return base


@pytest.mark.parametrize("mz", [False, True])
def test_events_and_png_no_profile(tmp_path, mz):
    root = tmp_path / "source"
    base = mv(root, mz=mz)
    result = scan(root, providers, target_locale="tr")
    assert result.profile and result.lines == 5 and result.images == 1, result.public()
    assert "MZ name fields" in result.profile.description
    assert result.speaker_lines == (0 if mz else 2)
    paths = [(base / local).relative_to(root).as_posix()
             for local in ("data/CommonEvents.json", "data/Map001.json", "img/pictures/Scene.png")]
    common, script, image = paths
    original = {key: (root / key).read_bytes() for key in paths}
    a, f = providers(validate_plan(result.profile))
    w = create_workspace({key: BytesIO(data) for key, data in original.items()},
                         result.profile, tmp_path / "work", a, f,
                         context=NativePackageContext("ja", "tr"), reserve_bytes=0)
    noop = export_workspace(w.root, tmp_path / "noop", a, f, reserve_bytes=0)
    assert {key: (noop.root / key).read_bytes() for key in paths} == original
    frame, = [asset["frames"][0]["image_path"] for asset in w.manifest["assets"] if asset["kind"] == "image"]
    doc, = [asset["document_path"] for asset in w.manifest["assets"] if asset["kind"] == "dialogue"
            and (w.root / asset["document_path"]).read_bytes() == original[script]]
    cfg = {"variant": "yttd-ja-v1"}
    parsed = f.parse("vn_yttd_mv:events", original[script], cfg)
    assert [u.speaker for u in parsed.units] == ([None] * 4 if mz else ["ルナ", "ルナ", None, None])
    with pytest.raises(FormatError):
        f.render(parsed, {parsed.units[0].key: "Broken"}, cfg)
    edits = {parsed.units[0].key: r"Günaydın\!", parsed.units[2].key: "Evet"}
    pixels = b"\xff\x01\x02\xff"
    changed = export_workspace(w.root, tmp_path / "edited", a, f, reserve_bytes=0,
                               document_replacements={doc: f.render(parsed, edits, cfg)},
                               image_replacements={frame: encode_rgba_png(1, 1, pixels)})
    _, fresh = providers(("vn_yttd_mv",))
    native = (changed.root / script).read_bytes()
    read = fresh.parse("vn_yttd_mv:events", native, cfg)
    assert [u.source for u in read.units] == [r"Günaydın\!", "こんにちは", "Evet", "いいえ"]
    assert native.count(b'"Evet"') == 2 and b"throw 'must not run'" in native
    assert (changed.root / common).read_bytes() == original[common]
    assert decode_png_rgba((changed.root / image).read_bytes()) == (1, 1, pixels)
    assert {key: (root / key).read_bytes() for key in paths} == original


def test_rpg_no_cross_game_or_extension_only_detection(tmp_path):
    base = mv(tmp_path)
    (base / "data/CommonEvents.json").write_bytes(b"[null]")
    path = base / "data/Map001.json"
    obj = json.loads(path.read_bytes())
    obj["events"][1]["id"] = 2
    path.write_bytes(compact(obj))
    assert not scan(tmp_path, providers).profile
    obj["events"][1]["id"] = 1
    path.write_bytes(compact(obj).replace('"はい"'.encode(), b'"other"', 1))
    assert not scan(tmp_path, providers).profile
    path.write_bytes(compact(obj))
    mv(tmp_path, mz=True)
    assert not scan(tmp_path, providers).profile


def menu():
    fields = [b"scene_save_title", b"scene_load_title", b"menu_note_text", b"menu_description",
              b"menu_note_sep", b"window_file_autosave", b"window_file_file", b"lang_name_native"]
    pairs = [symbol(name) + typed(b'"', name) for name in fields]
    for key, size in ((b"scene_end_commands", 2), (b"menu_commands1", 3), (b"menu_commands2", 3)):
        pairs.append(symbol(key) + array(*(typed(b'"', b"Command") for _ in range(size))))
    pairs.append(symbol(b"menu_bio") + b"{" + number(4) + b"".join(
        integer(i) + typed(b'"', b"Biography") for i in range(1, 5)))
    return b"\x04\x08{" + number(len(pairs)) + b"".join(pairs)


def langs(root, *, with_index=True, tagged=False, with_menu=False):
    for name in ("Game.ini", "mkxp.conf"):
        (root / name).write_bytes(b"marker")
    with ZipFile(root / "lang.dat", "w") as archive:
        if with_index:
            archive.writestr("lang/index.rxdata", b"unmodified")
        for code in ("fr", "de"):
            text = b"Hallo" if code == "de" else b"Bonjour"
            if tagged:
                text += b"\\e[11]"
            archive.writestr(f"lang/{code}/lang.rxdata", locale(message(101, text)))
            archive.writestr(f"lang/{code}/meta.rxdata", menu() if with_menu else b"untouched")
            archive.writestr(f"lang/{code}/Graphics/Text.png", encode_rgba_png(1, 1, b"\x10\x20\x30\xff"))


def test_plain_language_zip_selects_only_declared_slot(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    langs(root)
    assert not scan(root, providers).profile
    assert not scan(root, providers, source_locale="en").profile
    result = scan(root, providers, source_locale="de")
    assert result.profile and result.lines == result.images == 1, result.public()
    assert "ASCII" in result.profile.description
    assert tuple(result.profile.source_locales) == ("de",)
    assert {r.pattern for r in result.profile.sources[0].rules} == {
        "lang/de/lang.rxdata", "lang/de/Graphics/Text.png"
    }
    assets, formats = providers(validate_plan(result.profile))
    raw = (root / "lang.dat").read_bytes()
    w = create_workspace({"lang.dat": BytesIO(raw)}, result.profile, tmp_path / "work", assets, formats,
                         context=NativePackageContext("de", "en"), reserve_bytes=0)
    doc, = [asset["document_path"] for asset in w.manifest["assets"] if asset["kind"] == "dialogue"]
    cfg = {"variant": "moon-locale-events-v1"}
    parsed = formats.parse("vn_moon_locale:dialogue", (w.root / doc).read_bytes(), cfg)
    assert [u.source for u in parsed.units] == ["Hallo"]
    changed = formats.render(parsed, {parsed.units[0].key: "Hello"}, cfg)
    out = export_workspace(w.root, tmp_path / "export", assets, formats, reserve_bytes=0,
                           document_replacements={doc: changed})
    with ZipFile(out.root / "lang.dat") as after, ZipFile(BytesIO(raw)) as before:
        assert before.namelist() == after.namelist()
        for name in before.namelist():
            assert after.read(name) == (changed if name == "lang/de/lang.rxdata" else before.read(name))
    assert (root / "lang.dat").read_bytes() == raw


def test_missing_index_or_unknown_tag_structure_cannot_fallback(tmp_path):
    langs(tmp_path, with_index=False, with_menu=True)
    assert not scan(tmp_path, providers, source_locale="de").profile
    langs(tmp_path, tagged=True, with_menu=True)
    assert not scan(tmp_path, providers, source_locale="de").profile


def test_menu_requires_valid_story_and_same_slot(tmp_path):
    langs(tmp_path, with_menu=True)
    result = scan(tmp_path, providers, source_locale="fr")
    assert result.profile and result.lines == 21 and result.images == 1, result.public()
    assert tuple(result.profile.source_locales) == ("fr",)
    assert validate_plan(result.profile) == ("vn_moon_locale",)
    source, = result.profile.sources
    story, = [r for r in source.rules if r.pattern == "lang/fr/lang.rxdata"]
    metadata, = [r for r in source.rules if r.pattern == "lang/fr/meta.rxdata"]
    for rules in [(metadata,), (replace(story, pattern="invalid"),),
                  (story, replace(metadata, pattern="lang/de/meta.rxdata"))]:
        with pytest.raises(GameAssetError):
            source_locales((replace(source, rules=rules),))
