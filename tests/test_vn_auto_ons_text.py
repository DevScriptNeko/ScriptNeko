"""Synthetic ONS examples. No game code, assets or edition fingerprints."""

import struct

import pytest

from plugins.vn_ons_english.plugin import FestivalScript
from plugins.vn_ponscripter.archive import NSAArchiveCodec
from scriptneko.formats import FormatRegistry, FormatError
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.sdk import RasterImageCodec, SingleFileArchiveCodec, encode_rgba_png
from scriptneko.vn_auto import ons_text, scan


_HEADER = b"; preface\r\n*DEFINE\r\ngame\r\n*START\r\n"
_SCRIPT = _HEADER + b'\x60Hi!@\r\nselect "\x60Keep",*a\r\n*a\r\n \x60Another line\\\n'
_CONFIG = {"variant": "ons-backtick-cp932-v1", "encoding": "cp932"}


def _hints(data):
    paths = frozenset({"game/0.txt", "game/arc.nsa"})
    container, = ons_text.candidates("game/0.TXT", data[:65536], paths)
    assert container.config == {"member_name": "0.TXT"}
    return ons_text.binding("game/0.TXT", "0.TXT", data, frozenset({"0.txt"}))


def test_edition_neutral_literal_slots_preserve_controls_and_skip_menu_arguments():
    binding = _hints(_SCRIPT)
    codec = FestivalScript()
    assert binding.codec_id == codec.format_id
    assert binding.config == _CONFIG
    doc = codec.parse(_SCRIPT, binding.config)
    assert [(u.source, u.speaker) for u in doc.units] == [("Hi!", None), ("Another line", None)]
    assert codec.render(doc, {}, _CONFIG) == _SCRIPT
    changed = codec.render(doc, {u.key: "星空" for u in doc.units}, _CONFIG)
    assert changed == _SCRIPT.replace(b"Hi!", "星空".encode("cp932")).replace(b"Another line", "星空".encode("cp932"))
    assert [u.source for u in codec.parse(changed, _CONFIG).units] == ["星空", "星空"]


def test_repeated_native_click_trigger_and_cp932_trail_bytes_are_preserved():
    header = _HEADER.replace(b"game", b'clickstr "@",2\ngame')
    # Both characters end in a byte that looks like a literal click command.
    pair = b"\x81\x40\x83\x5c"
    raw = header + b"\x60  Hi" + pair + b"@@\r\n"
    codec = FestivalScript()
    doc = codec.parse(raw, _CONFIG)
    unit, = doc.units
    assert unit.source == "Hi" + pair.decode("cp932")
    assert codec.render(doc, {unit.key: "New"}, _CONFIG) == header + b"\x60  New@@\r\n"


def test_multibyte_custom_click_is_never_translated_or_introduced():
    header = _HEADER.replace(b"game", 'clickstr "。",1\ngame'.encode("cp932"))
    raw = header + "\x60Keep。@\n\x60Change@\n".encode("cp932")
    codec = FestivalScript()
    doc = codec.parse(raw, _CONFIG)
    unit, = doc.units
    assert unit.source == "Change"
    with pytest.raises(FormatError):
        codec.render(doc, {unit.key: "Bad。"}, _CONFIG)


@pytest.mark.parametrize("line", [b'clickstr "$",2', b'clickstr $1,2', b'defsub game',
                                  b'if %1=1 clickstr "@",2', b'clickstr "@",2\nclickstr "@",2'])
def test_unqualified_dispatch_is_rejected(line):
    with pytest.raises(FormatError):
        FestivalScript().parse(_SCRIPT.replace(b"game", line + b"\ngame"), _CONFIG)


def test_an_unknown_script_never_inherits_a_game_specific_speaker():
    raw = _HEADER + b'mov $1,"Example"\n$1\n' + b"\n" * 139 + b'\x60Example: Hi@\n'
    doc = FestivalScript().parse(raw, _CONFIG)
    unit, = doc.units
    assert unit.key == "backtick-146"
    assert unit.source == "Example: Hi" and unit.speaker is None
    with pytest.raises(FormatError):
        FestivalScript().render(doc, {}, {"edition": "plain-song"})


@pytest.mark.parametrize("extra", ["0.utf", "00.txt", "0.utf.txt", "pscript.dat", "nscript.dat",
                                    "01.txt", "1.txt", "99.txt", "nscr_sec.dat"])
def test_competing_entry_points_and_numbered_siblings_block_discovery(extra):
    assert not ons_text.candidates("0.txt", _SCRIPT, frozenset({"0.txt", extra}))


def test_ignores_archives_and_originals_outside_the_single_plain_root():
    assert not ons_text.marker("saved/ORIGINALS/0.txt")
    assert not ons_text.interested("originals/arc.nsa")
    assert not ons_text.interested("0.utf")
    assert not ons_text.candidates("other/arc.nsa", b"x" * 64, frozenset({"game/0.txt"}))
    assert not ons_text.member_candidate("arc.nsa", "0.txt")
    assert not ons_text.member_candidate("0.txt", "wrong.txt")


def test_a_long_intro_needs_independent_control_evidence_and_full_confirmation():
    header = b"*intro\ngoto *scene\n" + b";" + b"x" * 70000 + b"\n"
    assert _hints(header + _SCRIPT).config == _CONFIG
    assert _hints(header + b"\x60Hi!\n") is None
    assert not ons_text.candidates("0.txt", header[:65536], frozenset({"0.txt"}))
    assert not ons_text.candidates("0.txt", b"unrelated", frozenset({"0.txt"}))


@pytest.mark.parametrize("raw", [
    b"\x60Hello", _SCRIPT + b"\0", _SCRIPT + b"\x81", _SCRIPT.replace(b"*START", b";*START"),
    _SCRIPT + b"*define\n", _HEADER + b"\x60#ff0000red\n", _HEADER + b"\x60!s12Speed\n",
    _HEADER + b"\x60Long" + b"a" * 2048, _HEADER + b"\x60$1\n",
    _HEADER + b"\x60\xe3\x81\x82\xe3\x81\x82\n", _HEADER + b"\x60Hi!\rreturn",
])
def test_codec_rechecks_full_script_and_fails_closed(raw):
    with pytest.raises(FormatError):
        FestivalScript().parse(raw, _CONFIG)


@pytest.mark.parametrize("edit", ["bad\x60cmd", "bad@more", "bad\\", "bad\nline", "Żółć", " bad",
                                  "bad@/", "bad!w10", "bad~style", "<bad>", "x" * 2000, ""])
def test_unrepresentable_edits_and_injected_controls_are_rejected(edit):
    codec = FestivalScript()
    document = codec.parse(_SCRIPT, _CONFIG)
    with pytest.raises(FormatError):
        codec.render(document, {document.units[0].key: edit}, _CONFIG)


def test_native_scan_proves_mixed_input_and_refuses_unrepresentable_locale(tmp_path):
    assets, formats = GameAssetRegistry(), FormatRegistry()
    assets.register_archive_codec(SingleFileArchiveCodec("vn_ponscripter:loose"))
    assets.register_archive_codec(NSAArchiveCodec())
    assets.register_image_codec(RasterImageCodec("vn_ponscripter:raster"))
    formats.register(FestivalScript())

    def providers(ids):
        assert ids == ons_text.PLUGIN_IDS
        return assets, formats

    png = encode_rgba_png(1, 1, bytes([80, 90, 100, 255]))
    record = b"sprite.png\0\0" + struct.pack(">III", 0, len(png), len(png))
    archive = struct.pack(">HI", 1, 6 + len(record)) + record + png
    (tmp_path / "arc.nsa").write_bytes(archive)
    (tmp_path / "0.txt").write_bytes(_SCRIPT)
    (tmp_path / "originals").mkdir()
    (tmp_path / "originals/0.txt").write_bytes(_SCRIPT)
    result = scan.scan(tmp_path, providers, target_locale="ja")
    assert scan.validate_plan(result.profile) == ons_text.PLUGIN_IDS
    assert (result.lines, result.speaker_lines, result.images) == (2, 0, 1)
    assert result.engine == ons_text.ENGINE and len(result.evidence) == 2
    assert all(r["original_sha256"] == r["noop_sha256"] != r["edited_sha256"] for r in result.evidence)
    failed = scan.scan(tmp_path, providers, target_locale="pl")
    assert failed.profile is None and failed.issues["encoding"]
    assert (tmp_path / "0.txt").read_bytes() == _SCRIPT
    assert (tmp_path / "arc.nsa").read_bytes() == archive
    (tmp_path / "0.utf").write_bytes(b"second marker")
    conflict = scan.scan(tmp_path, providers)
    assert conflict.profile is None and conflict.issues["ambiguous"]
