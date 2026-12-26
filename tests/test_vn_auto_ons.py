"""Owned plain scripts and synthetic index records. No installation required."""

import bz2
from io import BytesIO
import struct

import pytest

from plugins.vn_ponscripter.archive import SARArchiveCodec
from plugins.vn_ponscripter.narcissu_scenario import PlainPonscripterLiterals
from plugins.vn_ponscripter.nbz_archive import NSANBZArchiveCodec
from plugins.vn_ponscripter.scenario import UminekoWHScenario
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.sdk import RasterImageCodec, encode_rgba_png
from scriptneko.vn_auto import ons
from scriptneko.vn_auto.probes import probe

_HEADER = b"\xef\xbb\xbf*define\r\ntextgosub *handler\r\n"
_WH = _HEADER + b"game\r\n*START\r\nlangen^Second #1@\r\nlangjp^No edit@\r\n*handler\r\nreturn\r\n"
_CARET = _HEADER + b'clickstr "", 2\r\ngame\r\n*Start\r\n^Hello@\r\n^Menu^,*entry\r\n*handler\r\nreturn\r\n'


@pytest.mark.parametrize(("data", "codec"), [(_WH, UminekoWHScenario), (_CARET, PlainPonscripterLiterals)])
def test_ons_plain_script_static_markers_and_native_readback(data, codec):
    path = "root/0.UTF"
    container, = ons.candidates(path, data, frozenset({"root/0.utf"}))
    assert container.config == {"member_name": "0.UTF"}
    binding = ons.binding(path, "0.UTF", data, frozenset({"0.utf"}))
    assert binding.codec_id == codec.format_id
    formats = FormatRegistry()
    formats.register(codec())
    result = probe(binding, data, GameAssetRegistry(), formats, "Próba")
    assert result.lines == 1 and not result.speaker_lines
    assert result.modified == data.replace(b"Second #1" if codec is UminekoWHScenario else b"Hello", "Próba".encode())


def test_ons_header_only_needs_definition_until_full_script_is_read():
    script = _WH.replace(b"textgosub", b";" + b"x" * 70000 + b"\ntextgosub")
    assert ons.candidates("0.utf", script[:65536], frozenset({"0.utf"}))
    assert ons.binding("0.utf", "0.utf", script, frozenset({"0.utf"}))


@pytest.mark.parametrize("data", [
    b"langen^spurious", _WH.replace(b"*START", b"*starting"), _WH.replace(b"textgosub", b";textgosub"),
    _WH + b"\0", _WH + b"\xff", _CARET.replace(b'""', b'"!"'), _CARET + b"langjp^another line",
])
def test_ons_rejects_unqualified_scripts(data):
    assert ons.binding("0.utf", "0.utf", data, frozenset({"0.utf"})) is None


def test_ons_opaque_and_competing_entry_points_are_never_loaded():
    for path in ("pscript.dat", "nscript.dat", "0.txt", "extra/other.utf", "arc.nsa.old", "game.exe"):
        assert not ons.interested(path)
        assert not ons.candidates(path, _WH, frozenset({"0.utf"}))
    assert not ons.candidates("0.utf", _WH, frozenset({"0.utf", "pscript.dat"}))
    assert not ons.member_candidate("arc.nsa", "0.utf")


def _archive(name=b"own.png", method=0, sar=False):
    png = encode_rgba_png(1, 1, bytes([10, 20, 30, 255]))
    payload = struct.pack(">I", len(png)) + bz2.compress(png) if method == 4 else png
    record = name + b"\0"
    if sar:
        record += struct.pack(">II", 0, len(payload))
    else:
        record += struct.pack(">BIII", method, 0, len(payload), len(png))
    return struct.pack(">HI", 1, 6 + len(record)) + record + payload


@pytest.mark.parametrize(("path", "codec"), [("arc1.nsa", NSANBZArchiveCodec), ("arc.sar", SARArchiveCodec)])
def test_ons_detects_archives_and_reopens_a_native_edit(path, codec):
    data = _archive(method=4 if path.endswith(".nsa") else 0, sar=path.endswith(".sar"))
    container, = ons.candidates(path, data, frozenset({"0.txt", path}))
    codec = codec()
    assert container.codec_id == codec.codec_id
    source = BytesIO(data)
    index = codec.inspect(source, container.config)
    member, = index.members
    payload = BytesIO()
    codec.read_member(source, index, member.key, payload, container.config)
    png = payload.getvalue()
    binding = ons.binding(path, member.name, png, frozenset({member.name}))
    assets = GameAssetRegistry()
    assets.register_image_codec(RasterImageCodec("vn_ponscripter:raster"))
    result = probe(binding, png, assets, FormatRegistry(), "")
    unedited = BytesIO()
    codec.rebuild(source, index, {}, unedited, container.config)
    assert unedited.getvalue() == data
    changed = BytesIO()
    codec.rebuild(source, index, {member.key: BytesIO(result.modified)}, changed, container.config)
    fresh = codec.inspect(changed, container.config)
    extracted = BytesIO()
    codec.read_member(changed, fresh, member.key, extracted, container.config)
    result.verify(extracted.getvalue())


def test_ons_compression_and_opaque_names_require_explicit_directory_evidence():
    paths = frozenset({"sub/pscript.dat", "sub/arc.nsa"})

    def pick(data):
        result = ons.candidates("sub/arc.nsa", data, paths)
        return result[0].codec_id if result else None

    assert pick(_archive()) == "vn_ponscripter:nsa"
    assert pick(_archive(name=b"\x81\x30.png")) == "vn_ponscripter:nsa-stored-ordinal"
    assert pick(_archive(name=b"\x81\x30.png", method=4)) is None
    assert pick(_archive(name=b"a.bmp", method=1)) == "vn_ponscripter:nsa-spb-lzss"
    assert pick(_archive(name=b"a.bmp", method=2)) == "vn_ponscripter:nsa-spb-lzss"
    assert pick(_archive(method=99)) is None
    assert pick(_archive()[:10]) is None
    assert pick(b"\0" * 40) is None
    assert not ons.candidates("other/arc.nsa", _archive(), paths)


def test_ons_qualifies_images_by_wire_format_including_ordinal_aliases():
    png = encode_rgba_png(1, 1, bytes([30, 30, 90, 255]))
    assert ons.binding("arc.nsa", "nsa-stored/member-000001", png, frozenset()).config == {"format": "png"}
    assert ons.binding("arc.nsa", "nsa-stored/member-000001", b"\0" * 80, frozenset()) is None
    assert ons.binding("arc.sar", "bad.png", b"not an image", frozenset()) is None
    assert not ons.member_candidate("arc.sar", "unrelated.dat")
    assert not ons.member_candidate("arc.nsa", "lossy.jpg")
