"""Local archive-to-workspace tests with a generated xAMI fixture."""
from io import BytesIO
import json
from pathlib import Path
import struct
import zlib

import pytest

from plugins.vn_rugp.plugin import setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.context import NativePackageContext
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import PluginContext, decode_png_rgba, encode_rgba_png
from scriptneko.vn_auto.scan import scan, validate_plan


def providers(ids):
    assert ids == ("vn_rugp",)
    ctx = PluginContext("vn_rugp")
    setup(ctx)
    a, f = GameAssetRegistry(), FormatRegistry()
    manifest = json.loads((Path(__file__).parents[1] / "plugins/engines/vn_rugp/plugin.json").read_bytes())
    for name, register in (("formats", f.register), ("archive_codecs", a.register_archive_codec),
                           ("image_codecs", a.register_image_codec)):
        assert set(getattr(ctx, name)) == set(manifest[name])
        for codec in getattr(ctx, name).values():
            register(codec)
    assert not a.list_profiles()
    return a, f


def fixture(script=True, extra=None):
    grp = struct.pack("<4shhhh", b"GRP\0", -5, 23, 2, 1) + bytes.fromhex("204060ff102030ff")
    data = [(0x1201, grp, True), (0x233, b"unchanged", True)]
    if script:
        second = "あのね".encode("cp932")
        scr = (struct.pack("<4s8I", b"SCR\0", 11, 2, 36, 5, 0xA, 42, len(second), 0xB)
               + b"Hello\0" + second + b"\0")
        data.append((0x502, scr, False))
    if extra is not None:
        data.append((0x503, extra, False))
    offset = 16 * (len(data) + 1)
    head = struct.pack("<4sIII", b"AMI\0", len(data), offset, 0)
    body = b""
    for uid, raw, packed in data:
        stored = zlib.compress(raw) if packed else raw
        head += struct.pack("<IIII", uid, offset + len(body), len(raw), len(stored) if packed else 0)
        body += stored
    return head + body


@pytest.mark.parametrize(("target", "lines"), [
    ("en", ("Good evening!", "Listen")),
    ("pl", ("Zażółć gęślą jaźń.", "ĄĆĘŁŃÓŚŹŻ ąćęłńóśźż")),
    ("tr", ("İğne oyası güzel, çiçekler ışıl ışıl.", "ÇĞİÖŞÜÂÎÛ çğıöşüâîû")),
])
def test_native_mixed_edit(tmp_path, target, lines):
    root = tmp_path / "source"
    root.mkdir()
    original = fixture()
    path = root / "data.ami"
    path.write_bytes(original)
    result = scan(root, providers, target_locale=target, amaterasu_latin=target != "en")
    assert result.profile and result.lines == 2 and result.images == 1 and not result.speaker_lines
    assert result.evidence[0]["trials"] == 2
    a, f = providers(validate_plan(result.profile))
    w = create_workspace({path.name: BytesIO(original)}, result.profile, tmp_path / "work", a, f,
                         context=NativePackageContext("ja", target), reserve_bytes=0)
    snapshot = export_workspace(w.root, tmp_path / "original", a, f, reserve_bytes=0)
    assert (snapshot.root / path.name).read_bytes() == original
    items = {item["kind"]: item for item in w.manifest["assets"]}
    script = items["dialogue"]["document_path"]
    frame = items["image"]["frames"][0]["image_path"]
    cfg = {"variant": "amaterasu-scr-v1", "encoding": "cp932"}
    if target != "en":
        cfg["glyph_map"] = "neko-latin-pl-tr-v1"
        assert "Neko Latin Bridge" in result.profile.description
    rule, = [r for r in result.profile.sources[0].rules if r.kind == "dialogue"]
    assert dict(rule.codec.config) == cfg
    doc = f.parse("vn_rugp:scr", (w.root / script).read_bytes(), cfg)
    assert [u.source for u in doc.units] == ["Hello", "あのね"]
    edits = {doc.units[0].key: lines[0], doc.units[1].key: lines[1]}
    pixels = bytes.fromhex("123456ff155579ff")
    changed = export_workspace(w.root, tmp_path / "edited", a, f, reserve_bytes=0,
                               document_replacements={script: f.render(doc, edits, cfg)},
                               image_replacements={frame: encode_rgba_png(2, 1, pixels)})
    fresh, formats = providers(("vn_rugp",))
    arc = result.profile.sources[0].archive
    with (changed.root / path.name).open("rb") as stream:
        index = fresh.inspect(arc.codec_id, stream, arc.config)
        values = {}
        fresh.read_members(arc.codec_id, stream, index, [m.key for m in index.members],
                           lambda m, data: values.update({m.name: data}), arc.config)
    assert values["00000233.dat"] == b"unchanged"
    assert values["00001201.grp"][:12] == struct.pack("<4shhhh", b"GRP\0", -5, 23, 2, 1)
    image = fresh.decode("vn_rugp:grp", values["00001201.grp"], {"variant": "amaterasu-grp-bgra32-v1"})
    assert decode_png_rgba(image.frames[0].png) == (2, 1, pixels)
    read = formats.parse("vn_rugp:scr", values["00000502.scr"], cfg)
    assert {u.key: u.source for u in read.units} == edits
    assert path.read_bytes() == original


@pytest.mark.parametrize("value", ["\ue200", "\ue223", "with \ue201", "[n]"])
def test_latin_map_requires_every_script_to_pass_including_unprobed_members(tmp_path, value):
    raw = value.encode("cp932")
    additional = struct.pack("<4s5I", b"SCR\0", 11, 1, 24, len(raw), 12) + raw + b"\0"
    (tmp_path / "data.ami").write_bytes(fixture(extra=additional))
    result = scan(tmp_path, providers, target_locale="tr-TR", amaterasu_latin=True)
    assert result.profile is None and result.issues["encoding"]


def test_latin_map_does_not_change_default_or_another_language(tmp_path):
    (tmp_path / "data.ami").write_bytes(fixture())
    assert not scan(tmp_path, providers, target_locale="pl", amaterasu_latin="yes").profile
    assert not scan(tmp_path, providers, target_locale="th", amaterasu_latin=True).profile
    normal = scan(tmp_path, providers, target_locale="en")
    assert scan(tmp_path, providers, target_locale="en", amaterasu_latin=True).profile == normal.profile


def test_refuse_if_only_artwork_or_unrepresentable_target_or_mixed_root(tmp_path):
    path = tmp_path / "data.ami"
    path.write_bytes(fixture(False))
    assert scan(tmp_path, providers).profile is None
    path.write_bytes(fixture())
    for target in ("tr", "pl"):
        r = scan(tmp_path, providers, target_locale=target)
        assert not r.profile and r.issues["encoding"]
    (tmp_path / "other").mkdir()
    (tmp_path / "other/data.ami").write_bytes(fixture())
    assert scan(tmp_path, providers).issues["ambiguous"]
    (tmp_path / "game.rio").write_bytes(b"not an AMI archive")
    (tmp_path / "game.rio.ici").write_bytes(b"")
    assert scan(tmp_path, providers).issues == {"rio_unsupported": 1}


@pytest.mark.parametrize("markers", [
    ("Setup.ini", "Setup.exe"),
    ("マブラヴ11.exe", "マブラヴ11.rio.002"),
    ("Plugins/mlhookv2.rpo", "マブラヴ11.rio.002"),
])
def test_dvd_with_translation_only_reads_root_ami(tmp_path, markers, monkeypatch):
    from scriptneko.vn_auto import scan as scanner
    from scriptneko.game_library.paths import open_readonly

    for name in ("マブラヴ11.rio", "マブラヴ11.RIO.ici", "rUGP.exe", "rvmm.dll", "VM60.dll", *markers):
        target = tmp_path / name
        target.parent.mkdir(exist_ok=True)
        target.touch()

    def only_ami(root, path):
        assert path == "Data.AMI"
        return open_readonly(root, path)

    def forbidden(*args):
        pytest.fail("No codecs should be loaded for DVD media alone or an ambiguous directory")

    monkeypatch.setattr(scanner, "open_readonly", only_ami)
    dvd = scan(tmp_path, forbidden)
    assert dvd.engine == "rUGP (RIO)" and dvd.issues == {"muvluv_dvd": 1}
    assert not dvd.profile and not dvd.witnesses
    (tmp_path / "Data.AMI").write_bytes(fixture())
    assert not scan(tmp_path, providers, target_locale="tr").profile
    result = scan(tmp_path, providers, target_locale="tr", amaterasu_latin=True)
    assert result.engine == "Amaterasu AMI" and not result.issues
    assert result.lines == 2 and result.images == 1
    assert [s.name for s in result.profile.sources] == ["Data.AMI"]
    assert [w["relative_path"] for w in result.witnesses] == ["Data.AMI"]
    assert result.layout != dvd.layout
    (tmp_path / "other").mkdir()
    (tmp_path / "other/data.ami").touch()
    assert scan(tmp_path, forbidden).issues == {"ambiguous": 1}
    (tmp_path / "other/another.rio").touch()
    assert scan(tmp_path, forbidden).issues == {"rio_unsupported": 1}


def test_steam_does_not_inherit_dvd_ami_support(tmp_path):
    for name in ("muvluv16.exe", "steam_appid.txt", "muvluv16.rio", "muvluv16.rio.002",
                 "muvluv16.rio.ici", "muvluv16.rio.ruo1"):
        (tmp_path / name).touch()
    (tmp_path / "data.ami").write_bytes(fixture())
    result = scan(tmp_path, lambda _: pytest.fail("Unexpected codec load"))
    assert not result.profile and result.issues == {"muvluv_rio": 1}
