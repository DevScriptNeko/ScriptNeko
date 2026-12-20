from io import BytesIO
from struct import pack, pack_into

import pytest

from plugins.vn_luca.kanon_font import KanonFontImage, VARIANT
from plugins.vn_luca.kanon_font_archive import KanonFontArchive, CONFIG as ARC_CONFIG
from plugins.vn_luca.loopers_pak import HEADER, DESCRIPTOR
from plugins.vn_luca.checksum import XXH64
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png

CFG = {"variant": VARIANT}


def tokens(rows):
    value, bit = 0, 0
    for code, wide in rows:
        value |= ((code << 1) | wide) << bit
        bit += 19 if wide else 16
    return value.to_bytes((bit + 7) // 8, "little")


def native(indices=b"\0\1\0\1"):
    header = b"CZ2\0" + pack("<IHHH", 18, len(indices), 1, 8) + b"\x12\x34\x56\x78"
    palette = bytes((10, 20, 30, 0, 10, 20, 30, 255)) + bytes((10, 20, 30, 0)) * 254
    body = tokens([(b, 0) for b in indices])
    return header + palette + pack("<III", 1, len(body), len(indices)) + body


def test_owned_indexed_atlas_noop_and_edit_preserve_header_and_pixels():
    codec = KanonFontImage()
    raw = native()
    doc = codec.decode(raw, CFG)
    assert codec.encode(doc, {}, CFG) == raw
    width, height, pixels = decode_png_rgba(doc.frames[0].png)
    target = pixels[4:8] + pixels[4:]
    rebuilt = codec.encode(doc, {"canvas": encode_rgba_png(width, height, target)}, CFG)
    assert rebuilt[:1042] == raw[:1042]
    assert decode_png_rgba(codec.decode(rebuilt, CFG).frames[0].png)[2] == target


@pytest.mark.parametrize(
    "rows,wanted",
    [([(65, 0), (257, 0)], b"AAA"), ([(65, 0), (66, 0), (257, 1)], b"ABAB")],
)
def test_variable_width_native_prefix_and_dictionary_self_reference(rows, wanted):
    body = tokens(rows)
    assert (
        KanonFontImage()._expand2(
            pack("<III", 1, len(body), len(wanted)) + body, len(wanted)
        )
        == wanted
    )


def test_reject_extra_tokens_truncation_and_unknown_dictionary():
    codec = KanonFontImage()
    for body, size in [
        (tokens([(300, 0)]), 1),
        (tokens([(65, 0), (66, 0)]), 1),
        (b"\1\0", 1),
    ]:
        with pytest.raises(GameAssetError):
            codec._expand2(pack("<III", 1, len(body), size) + body, size)
    raw = native()
    with pytest.raises(GameAssetError):
        codec.decode(raw[:-1], CFG)


def test_font_coverage_rejects_unknown_rgb_and_unrepresented_alpha():
    codec = KanonFontImage()
    raw = native()
    doc = codec.decode(raw, CFG)
    for color in (bytes((11, 20, 30, 255)), bytes((10, 20, 30, 123))):
        with pytest.raises(GameAssetError):
            codec.encode(doc, {"canvas": encode_rgba_png(4, 1, color * 4)}, CFG)
    changed = bytearray(raw)
    changed[18] ^= 1
    with pytest.raises(GameAssetError):
        codec.decode(bytes(changed), CFG)


def test_large_literal_chunks_restart_dictionary_and_preserve_all_indices():
    codec = KanonFontImage()
    values = bytes(range(256)) * 300
    assert codec._expand2(codec._pack(values), len(values)) == values


def font_archive():
    payload = native()
    names = b"".join(f"owned-{i}".encode() + b"\0" for i in range(13))
    names_at = 44 + 13 * 8
    checksum_at = names_at + len(names)
    raw = bytearray(2048 * 14)
    raw[:34] = HEADER.pack(2048, 13, 100, 2048, 0, 0, 0, 0, 1, 6)
    raw[34:40] = DESCRIPTOR.pack(10, 8, checksum_at)
    pack_into("<I", raw, 40, names_at)
    raw[names_at:checksum_at] = names
    for i in range(13):
        pack_into("<II", raw, 44 + 8 * i, i + 1, len(payload))
        pack_into("<Q", raw, checksum_at + 8 * i, XXH64().update(payload).intdigest())
        raw[(i + 1) * 2048 : (i + 1) * 2048 + len(payload)] = payload
    return bytes(raw)


def test_font_archive_native_checksums_and_immutable_font_geometry():
    raw = font_archive()
    arc = KanonFontArchive()
    source = BytesIO(raw)
    index = arc.inspect(source, ARC_CONFIG)
    noop = BytesIO()
    arc.rebuild(source, index, {}, noop, ARC_CONFIG)
    assert noop.getvalue() == raw
    member = index.members[0]
    value = BytesIO()
    arc.read_member(source, index, member.key, value, ARC_CONFIG)
    image = KanonFontImage()
    doc = image.decode(value.getvalue(), CFG)
    width, height, pixels = decode_png_rgba(doc.frames[0].png)
    edited = image.encode(
        doc, {"canvas": encode_rgba_png(width, height, pixels[4:8] + pixels[4:])}, CFG
    )
    out = BytesIO()
    arc.rebuild(source, index, {member.key: BytesIO(edited)}, out, ARC_CONFIG)
    fresh = arc.inspect(out, ARC_CONFIG)
    actual = BytesIO()
    arc.read_member(out, fresh, member.key, actual, ARC_CONFIG)
    assert actual.getvalue() == edited and source.getvalue() == raw
    wrong = bytearray(edited)
    wrong[14] ^= 1
    with pytest.raises(GameAssetError):
        arc.rebuild(source, index, {member.key: BytesIO(wrong)}, BytesIO(), ARC_CONFIG)
