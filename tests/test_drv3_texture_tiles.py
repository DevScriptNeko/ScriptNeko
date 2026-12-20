"""Verify exact SDK tile edits and compressed block isolation."""
import pytest
from io import BytesIO
from struct import pack, pack_into

from plugins.vn_unity_container.bc7 import two_color_block
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png
from plugins.vn_drv3.texture_image import ATLAS_VARIANT, COMPACT_VARIANT, HEADER, MAGIC, VARIANT, TightMipImage
from plugins.vn_drv3.packed_texture import PackedMipImage, pack_projection, unpack_projection
from plugins.vn_drv3.texture_tiles import TextureTile, decode_tile, write_exact_palette_tile
from plugins.vn_drv3.cpk_spc import spc_index
from plugins.vn_drv3.texture_transport import NativeTexture, TextureExtent, read_texture, rebuild_spc_textures
from plugins.vn_drv3.spc_accel import unpack_mode2
from plugins.vn_drv3.spc_storage import unpack_mode2_python


@pytest.mark.parametrize(('fmt', 'block', 'pixel'), (
    (15, bytes.fromhex('ffff000000000000'), bytes((0, 0, 0, 255))),
    (17, bytes.fromhex('ffff000000000000ffff000000000000'), bytes((0, 0, 0, 255))),
    (20, (bytes((255, 0)) + bytes(6)) * 2, bytes((0, 0, 0, 255))),
    (28, two_color_block(bytes(64)), bytes((255, 255, 255, 255))),
))
def test_tile_writes_preserve_adjacent_block_and_reject_inexact_color(fmt, block, pixel):
    left = TextureTile(0, 0, 0, 4, 4)
    right = TextureTile(0, 4, 0, 4, 4)
    native = bytearray(block * 2)
    baseline = decode_tile(native, fmt, 8, 4, right)
    assert baseline[:4] != pixel
    target = pixel + baseline[4:]
    write_exact_palette_tile(native, fmt, 8, 4, right, target)
    assert decode_tile(native, fmt, 8, 4, right) == target
    assert native[:len(block)] == block and decode_tile(native, fmt, 8, 4, left) == baseline
    edited = bytes(native)
    with pytest.raises((GameAssetError, ValueError)):
        write_exact_palette_tile(native, fmt, 8, 4, right, bytes((17, 20, 155, 19)) + target[4:])
    assert native == edited


def test_bgra_edge_tile_preserves_surrounding_pixels():
    native = bytearray(bytes((0, 0, 255, 255)) * 15)
    tile = TextureTile(0, 4, 1, 1, 2)
    expected = bytes((0, 0, 255, 255, 17, 20, 155, 19))
    old = bytes(native)
    write_exact_palette_tile(native, 1, 5, 3, tile, expected)
    assert decode_tile(native, 1, 5, 3, tile) == expected
    assert native[:36] == old[:36] and native[40:56] == old[40:56]


def test_sdk_png_edit_keeps_other_tiles_and_mips_identical():
    codec = TightMipImage()
    config = {'variant': VARIANT}
    width, height = 1028, 4
    block = bytes.fromhex('ffff000000000000')
    raw = HEADER.pack(MAGIC, width, height, 15, 2) + block * (257 + 129)
    document = codec.decode(raw, config)
    assert [frame.frame_id for frame in document.frames] == ['mip-0-0-0', 'mip-0-1024-0', 'mip-1-0-0']
    assert codec.encode(document, {}, config) == raw
    tile = document.frames[1]
    assert decode_png_rgba(tile.png)[:2] == (4, 4)
    new_png = encode_rgba_png(4, 4, bytes((0, 0, 0, 255)) * 16)
    changed = codec.encode(document, {tile.frame_id: new_png}, config)
    fresh = codec.decode(changed, config)
    assert fresh.frames[1].png == new_png
    assert fresh.frames[0].png == document.frames[0].png
    assert fresh.frames[2].png == document.frames[2].png
    assert changed[:HEADER.size + 256 * 8] == raw[:HEADER.size + 256 * 8]
    assert changed[HEADER.size + 257 * 8:] == raw[HEADER.size + 257 * 8:]


def test_native_spc_bank_and_text_change_together():
    def record(name, data):
        name += b'\0'
        return (pack('<HHIII', 1, 7, len(data), len(data), len(name) - 1)
                + bytes(16) + name + bytes(-len(name) % 16)
                + data + bytes(-len(data) % 16))

    header = bytearray(80)
    header[:4], header[64:68] = b'CPS.', b'Root'
    pack_into('<I', header, 40, 3)
    bank = b'side1234' + bytes.fromhex('ffff000000000000') + b'sideTAIL'
    raw = bytes(header) + record(b'owned.srdv', bank) + record(b'string.stx', b'old') + record(b'opaque', b'keep')
    texture = NativeTexture(4, 4, 15, (TextureExtent(0, 8, 8),))
    projection = read_texture(raw, texture)
    assert rebuild_spc_textures(raw, {texture: projection}) == raw
    codec = TightMipImage()
    config = {'variant': VARIANT}
    replacement = encode_rgba_png(4, 4, bytes((0, 0, 0, 255)) * 16)
    encoded = codec.encode(codec.decode(projection, config), {'mip-0-0-0': replacement}, config)
    rebuilt = rebuild_spc_textures(raw, {texture: encoded}, {1: b'new replaced text fixture'})
    assert codec.decode(read_texture(rebuilt, texture), config).frames[0].png == replacement
    original = spc_index(BytesIO(raw), 0, len(raw))
    fresh = spc_index(BytesIO(rebuilt), 0, len(rebuilt))
    bank_start = fresh[0].start
    assert rebuilt[bank_start:bank_start + 8] == bank[:8]
    assert rebuilt[bank_start + 16:bank_start + 24] == bank[-8:]
    assert rebuilt[fresh[1].start:fresh[1].start + fresh[1].stored] == b'new replaced text fixture'
    assert rebuilt[fresh[2].record:fresh[2].stop] == raw[original[2].record:original[2].stop]


@pytest.mark.parametrize('raw', (bytes(range(251)), b'texture' * 1000))
def test_lossless_projection_and_bad_length(raw):
    packed = pack_projection(raw)
    assert unpack_projection(packed) == raw
    with pytest.raises(GameAssetError):
        unpack_projection(packed[:4] + bytes(4) + packed[8:])


def test_compressed_image_codec_preserves_exact_unchanged_tiles():
    codec = PackedMipImage()
    config = {'variant': VARIANT}
    block = bytes.fromhex('ffff000000000000')
    initial = HEADER.pack(MAGIC, 1028, 4, 15, 2) + block * (257 + 129)
    packed = pack_projection(initial)
    assert len(packed) < len(initial)
    document = codec.decode(packed, config)
    assert codec.encode(document, {}, config) is packed
    png = encode_rgba_png(4, 4, bytes((0, 0, 0, 255)) * 16)
    edited = codec.encode(document, {document.frames[1].frame_id: png}, config)
    fresh = codec.decode(edited, config)
    assert fresh.frames[1].png == png
    assert (fresh.frames[0], fresh.frames[2]) == (document.frames[0], document.frames[2])
    restored = unpack_projection(edited)
    assert restored[:HEADER.size + 256 * 8] == initial[:HEADER.size + 256 * 8]
    assert restored[HEADER.size + 257 * 8:] == initial[HEADER.size + 257 * 8:]


def test_compact_tile_recipe_keeps_older_frame_keys_and_enables_larger_tile():
    codec = TightMipImage()
    block = bytes.fromhex('ffff000000000000')
    raw = HEADER.pack(MAGIC, 2052, 4, 15, 1) + block * 513
    legacy = codec.decode(raw, {'variant': VARIANT})
    config = {'variant': COMPACT_VARIANT}
    compact = codec.decode(raw, config)
    assert [frame.frame_id for frame in legacy.frames] == ['mip-0-0-0', 'mip-0-1024-0', 'mip-0-2048-0']
    assert [frame.width for frame in compact.frames] == [2048, 4]
    tile = compact.frames[-1]
    replacement = encode_rgba_png(4, 4, bytes((0, 0, 0, 255)) * 16)
    fresh = codec.decode(codec.encode(compact, {tile.frame_id: replacement}, config), config)
    assert fresh.frames[0] == compact.frames[0] and fresh.frames[-1].png == replacement


def test_mip_atlas_edits_individual_levels_and_refuses_nonzero_padding():
    codec = TightMipImage()
    config = {'variant': ATLAS_VARIANT}
    block = bytes.fromhex('ffff000000000000')
    raw = HEADER.pack(MAGIC, 16, 16, 15, 4) + block * 22
    document = codec.decode(raw, config)
    assert [f.frame_id for f in document.frames] == ['mip-0-0-0', 'mip-tail']
    atlas = document.frames[-1]
    width, height, pixels = decode_png_rgba(atlas.png)
    assert (width, height) == (8, 14)
    changed = bytearray(pixels)
    changed[8 * 8 * 4:8 * 8 * 4 + 4] = bytes((0, 0, 0, 255))
    png = encode_rgba_png(width, height, bytes(changed))
    output = codec.encode(document, {'mip-tail': png}, config)
    assert output[:HEADER.size + 20 * 8] == raw[:HEADER.size + 20 * 8]
    assert output[-8:] == raw[-8:]
    assert codec.decode(output, config).frames[-1].png == png
    changed[(8 * 8 + 4) * 4 + 3] = 1
    with pytest.raises(GameAssetError):
        codec.encode(document, {'mip-tail': encode_rgba_png(width, height, bytes(changed))}, config)


def test_compiled_spc_decoder_matches_fallback_and_rejects_bad_bounds():
    pytest.importorskip('numba')
    repeated = b'\x80K' + bytes.fromhex('ffff')
    assert unpack_mode2(repeated, 66) == unpack_mode2_python(repeated, 66) == b'K' * 66
    for raw, expected in ((repeated, 65), (repeated[:-1], 66), (b'\x00\xff\x03', 2), (b'\x00', 0)):
        if raw == b'\x00':
            assert unpack_mode2(raw, expected) == unpack_mode2_python(raw, expected) == b''
        else:
            for decode in (unpack_mode2, unpack_mode2_python):
                with pytest.raises(ValueError):
                    decode(raw, expected)
