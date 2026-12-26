"""Synthetic, inert Tyrano fixtures for local ASAR qualification."""

from hashlib import sha256
from io import BytesIO
import json

import pytest

from plugins.vn_tyrano_electron.apng import NativeApngImage
from plugins.vn_tyrano_electron.archive import AsarArchiveCodec
from plugins.vn_tyrano_electron.terminal_else import TyranoTerminalElseUi
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.sdk import GameAssetError, RasterImageCodec, encode_rgba_png
from scriptneko.vn_auto import scan, tyrano
from test_rewrite_tyrano_asar import fixture, framed
from test_tyrano_apng import fixture as animation


_PATH = "resources/app.asar"
_METADATA = {"version": b"7.1.2"}
_MARKERS = {
    "index.html": b"synthetic", "package.json": b"{}",
    "tyrano/tyrano.js": b"not executable", "tyrano/tyrano.css": b"synthetic",
    "tyrano/plugins/kag/kag.js": b"not executable", "data/system/Config.tjs": b"synthetic",
}
_FIRST = b"""[iscript]
if (example)
{
if (territory == "JP")
{
sf.fbflang = 1;
}
else if (territory == "CN")
{
sf.fbflang = 2;
}
else if (territory == "TW" || territory == "MO" || territory == "HK")
{
sf.fbflang = 3;
}
else
{
sf.fbflang = 0;
}
}
// Default to English.
else
{
sf.fbflang = 0;
}
[endscript]
"""
_SCENE = (
    b"Unconditional[p]\n"
    b'[if exp="sf.fbflang == 1"]\n#Other\nDifferent language[p]\n'
    b'[elsif exp="sf.fbflang == 0"]\n#Actor:face\nA line[p]\n'
    b'[glink text="Choice" target="*same"]\n'
    b"[else]\nAlternative[p]\n[endif]\n"
    b'[if exp="sf.fbflang != 1"]\nUnknown[p]\n[endif]\n'
    b"[iscript]\nthrow never_execute();\n[endscript]\n"
)


def _providers(ids):
    assert ids == ("vn_tyrano_electron",)
    assets, formats = GameAssetRegistry(), FormatRegistry()
    assets.register_archive_codec(AsarArchiveCodec())
    assets.register_image_codec(NativeApngImage())
    assets.register_image_codec(RasterImageCodec("vn_tyrano_electron:png", version="1.0.0"))
    formats.register(TyranoTerminalElseUi())
    return assets, formats


def _archive(first=_FIRST, scene=_SCENE):
    return fixture([*_MARKERS.items(), (tyrano.FIRST, first),
                    ("data/scenario/scene.ks", scene),
                    ("data/others/plugin/private.ks", _SCENE),
                    ("data/image/a.png", encode_rgba_png(1, 1, bytes([18, 30, 42, 255]))),
                    ("data/bgimage/b.png", animation()), ("opaque.bin", b"Keep unchanged")])


def _scan(tmp_path, raw):
    (tmp_path / _PATH).parent.mkdir()
    (tmp_path / _PATH).write_bytes(raw)
    (tmp_path / "version").write_bytes(_METADATA["version"])
    result = scan.scan(tmp_path, _providers, target_locale="pl", temp_dir=tmp_path)
    assert (tmp_path / _PATH).read_bytes() == raw
    return result


def test_electron_launcher_is_not_a_tyrano_game(tmp_path):
    raw = fixture([("data/scenario/first.ks", _FIRST), ("package.json", b"{}")])
    result = _scan(tmp_path, raw)
    assert not result.engine and not result.profile and not result.evidence
    assert result.issues["unsupported"] and result.issues["no_dialogue"]


def test_host_preflight_mixed_rebuild_and_reopen(tmp_path):
    raw = _archive()
    result = _scan(tmp_path, raw)
    assert result.engine == tyrano.ENGINE
    assert result.profile is not None
    assert result.profile.source_locales == ("en",)
    assert scan.validate_plan(result.profile) == tyrano.PLUGIN_IDS
    assert (result.lines, result.speaker_lines, result.images) == (2, 1, 2)
    proof, = result.evidence
    assert proof["trials"] == proof["editable"] == 3
    assert proof["noop_sha256"] == proof["original_sha256"] == sha256(raw).hexdigest()
    assert proof["edited_sha256"] != proof["original_sha256"]
    assert set(result.dependencies) == {"version"}


@pytest.mark.parametrize("first", [
    b"", b"[iscript]\nsf.fbflang = 0;\n[endscript]\n",
    _FIRST.replace(b"Default to English.", b"Default to Japanese."),
    _FIRST.replace(b"sf.fbflang = 0;", b"sf.fbflang = 3;", 1),
    _FIRST.replace(b"sf.fbflang = 1;", b"sf.fbflang = 0;"),
    _FIRST.replace(b"territory", b"other", 1),
    _FIRST.replace(b"[endscript]", b"sf.fbflang = wrong;\n[endscript]"),
    _FIRST.replace(b"[endscript]", b"sf.fbflang += 1;\n[endscript]"),
    _FIRST.replace(b"[endscript]", b"sf['fbflang'] = 1;\n[endscript]"),
    _FIRST.replace(b"[endscript]", b"// Default to English.\n[endscript]"),
    b"@ignore\n" + _FIRST + b"@endignore\n",
    _FIRST.replace(b"[endscript]", b""),
    _FIRST + _FIRST, b"/*\n" + _FIRST + b"*/\n",
    _FIRST + b"\xff", _FIRST + b" " * (128 * 1024),
])
def test_host_rejects_missing_ambiguous_or_unqualified_language_evidence(tmp_path, first):
    assert not tyrano.english(first)
    result = _scan(tmp_path, _archive(first=first))
    assert result.profile is None and not result.lines and not result.images


def test_only_explicit_english_spans_and_source_speakers_are_exposed():
    assert tyrano.english(b"\xef\xbb\xbf" + _FIRST.replace(b"\n", b"\r\n"))
    assert tyrano.english(_FIRST + b'[if exp="sf.fbflang == 0"]\nEnglish[p]\n[endif]\n')
    member = "data/scenario/scene.ks"
    names = frozenset({*(name.casefold() for name in _MARKERS), tyrano.FIRST, member})
    assert not tyrano.binding(_PATH, member, _SCENE, names, _METADATA)
    assert not tyrano.binding(_PATH, member, _SCENE, names - {"tyrano/tyrano.js"}, _METADATA, True)
    rule = tyrano.binding(_PATH, member, _SCENE, names, _METADATA, True)
    codec = TyranoTerminalElseUi()
    assert rule.codec_id == codec.format_id
    document = codec.parse(_SCENE, rule.config)
    assert [(unit.source, unit.speaker) for unit in document.units] == [("A line", "Actor"), ("Choice", None)]
    changed = codec.render(document, {document.units[0].key: "Żółw"}, rule.config)
    assert changed == _SCENE.replace(b"A line", "Żółw".encode())
    assert TyranoTerminalElseUi().parse(changed, rule.config).units[0].source == "Żółw"


def test_no_guessing_from_extensions_or_unknown_electron_versions():
    raw = _archive()
    for path in ("app.asar", "resources/other.asar", "package.nw/index.html", "package.nw/english.xml"):
        assert not tyrano.interested(path)
    for member in ("data/others/plugin/private.ks", "data/image/a.jpg", "main.js", "tyrano/images/a.png"):
        assert not tyrano.member_candidate(_PATH, member)
    for metadata in (None, {}, {"version": b"7.1.20"}, {"version": b"30.0.0"}):
        assert not tyrano.candidates(_PATH, raw, frozenset({_PATH}), metadata)
    for prefix in ("resources/app/", "resources/app.asar.unpacked/"):
        assert not tyrano.candidates(_PATH, raw, frozenset({_PATH, prefix + "other"}), _METADATA)
    for header in (raw[:16], b"not an ASAR", b"\0" * 17, raw[:4] + b"\xff" * 4 + raw[8:]):
        assert not tyrano.candidates(_PATH, header, frozenset({_PATH}), _METADATA)


def test_archive_with_integrity_metadata_is_never_editable():
    raw = framed(json.dumps({"files": {"a": {"size": 1, "offset": "0", "integrity": {}}}}).encode()) + b"x"
    hint, = tyrano.candidates(_PATH, raw, frozenset({_PATH}), _METADATA)
    with pytest.raises(GameAssetError) as error:
        AsarArchiveCodec().inspect(BytesIO(raw), hint.config)
    assert error.value.code == "protected"
