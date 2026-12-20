from io import BytesIO
from struct import pack_into

import pytest

from plugins.vn_dwpack.archive import DwPackArchive, HEADER, ROW, VARIANT, directory
from plugins.vn_dwpack.huffman import compress, decompress
from plugins.vn_dwpack.tid import TidTexture, VARIANT as TID
from scriptneko.sdk import GameAssetError, encode_rgba_png


@pytest.mark.parametrize('data', (b'Z' * 193, bytes(range(256)) * 560))
def test_divide_huffman_exact_expansion_and_prefix(data):
    compressed = compress(data)
    assert decompress(compressed, len(data)) == data
    assert decompress(compressed, len(data), prefix=7) == data[:7]
    with pytest.raises(GameAssetError):
        decompress(compressed[:-1], len(data))


def test_dw_pack_appends_compressed_edit_and_preserves_opaque_member():
    first = b'Raw unchanged'
    original = b'Message'
    original_packed = compress(original)
    source_raw = (HEADER.pack(b'DW_PACK\0', 0, 2, 0)
                  + ROW.pack(0, 0, b'opaque.bin', 0, len(first), len(first), 0, 0)
                  + ROW.pack(0, 1, b'story.dat', 0, len(original_packed), len(original), 1, len(first))
                  + first + original_packed)
    source = BytesIO(source_raw)
    codec = DwPackArchive()
    config = {'variant': VARIANT}
    index = codec.inspect(source, config)
    key = index.members[1].key

    noop = BytesIO()
    codec.rebuild(source, index, {key: BytesIO(original)}, noop, config)
    assert noop.getvalue() == source_raw
    changed = b'Longer edited native message'
    output = BytesIO()
    codec.rebuild(source, index, {key: BytesIO(changed)}, output, config)
    slots, _, _ = directory(output)
    assert slots[1].compressed == 1 and slots[1].offset == len(source_raw)
    rebuilt = codec.inspect(output, config)
    for member, expected in zip(rebuilt.members, (first, changed), strict=True):
        target = BytesIO()
        codec.read_member(output, rebuilt, member.key, target, config)
        assert target.getvalue() == expected
    assert source.getvalue() == source_raw


@pytest.mark.parametrize('version,endian,alpha_first', ((0x90,'<',False),(0x93,'>',True)))
def test_tid_linear_pixel_edits_preserve_native_header(version, endian, alpha_first):
    header = bytearray(128)
    header[:4] = b'TID' + bytes((version,))
    pack_into(endian+'II', header, 4, 132, 128)
    pack_into(endian+'III', header, 0x44, 1, 1, 32)
    pack_into(endian+'I', header, 0x58, 4)
    source_pixel = b'\x01\x02\x03\x04'
    stored = source_pixel[-1:] + source_pixel[:3] if alpha_first else source_pixel
    codec = TidTexture()
    config = {'variant': TID}
    original = codec.decode(bytes(header)+stored, config)
    assert original.frames[0].png == encode_rgba_png(1,1,source_pixel)
    changed = b'\x05\x06\x07\x08'
    png = encode_rgba_png(1,1,changed)
    edited = codec.encode(original, {'image':png}, config)
    assert edited[:128] == header
    assert codec.decode(edited,config).frames[0].png == png

def test_tid_morton_reorders_square_and_rectangular_block_grids():
    from plugins.vn_dwpack.tid import morton_blocks

    sequential = bytes(range(16))
    expected = bytes((0, 1, 4, 5, 2, 3, 6, 7, 8, 9, 12, 13, 10, 11, 14, 15))
    assert morton_blocks(sequential, 16, 16, 1) == expected
    assert morton_blocks(expected, 16, 16, 1, to_native=True) == sequential
    rectangle = bytes((0, 1, 4, 5, 2, 3, 6, 7))
    assert morton_blocks(bytes(range(8)), 16, 8, 1) == rectangle
    assert morton_blocks(rectangle, 16, 8, 1, to_native=True) == bytes(range(8))
