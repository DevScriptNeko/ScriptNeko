from io import BytesIO
from struct import pack
from zlib import crc32

import pytest

from plugins.vn_hunex_pc import dialogue, hgtc, hlzs, hpb
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png


def texture(flag, pixels, palette=b''):
    header = pack('<8I', 0x43544748, 0x10000, 1, 0, 0, 0, 0, 0)
    width = 2 | (1 << 16)
    row = pack('<8I', 0, width, width, flag, 64 if palette else 0, 64 + len(palette), 0, 0)
    return header + row + palette + pixels


def test_native_indexed_colors_round_trip_with_alpha_and_preserved_sibling():
    raw = texture(0x21000000, b'\x00\x01', b'\x01\x02\x03\x04\x05\x06\x07\x08' + bytes(1016))
    codec = hgtc.HgtcBgra()
    config = {'variant': hgtc.VARIANT}
    document = codec.decode(raw, config)
    assert decode_png_rgba(document.frames[0].png)[2] == bytes((3, 2, 1, 4, 7, 6, 5, 8))
    assert codec.encode(document, {}, config) == raw
    rgba = bytes((60, 80, 90, 100, 7, 6, 5, 8))
    result = codec.encode(document, {'texture-00': encode_rgba_png(2, 1, rgba)}, config)
    assert result[:64] == raw[:64]
    assert result[-1] == raw[-1]
    assert decode_png_rgba(codec.decode(result, config).frames[0].png)[2] == rgba


def test_opaque_texture_requires_opaque_replacement():
    raw = texture(0x08000000, bytes((10, 20, 30, 40, 50, 60)))
    codec = hgtc.HgtcBgra()
    config = {'variant': hgtc.VARIANT}
    doc = codec.decode(raw, config)
    assert decode_png_rgba(doc.frames[0].png)[2] == bytes((10, 20, 30, 255, 40, 50, 60, 255))
    with pytest.raises(GameAssetError, match='cannot represent transparency'):
        codec.encode(doc, {'texture-00': encode_rgba_png(2, 1, bytes(8))}, config)


def test_hp_volume_checks_stored_and_expanded_crc_with_plain_hlzs():
    raw = b'Test data in a synthetic HLZS fixture.' * 30
    stored = hlzs.pack(raw, b'HLZS' + bytes(28))
    row = hpb.Row('member', 0, len(stored), len(raw), crc32(stored), crc32(raw), 0)
    assert hpb.native_member(BytesIO(stored), row) == raw
    changed = stored[:-1] + bytes((stored[-1] ^ 1,))
    with pytest.raises(GameAssetError, match='stored member CRC'):
        hpb.native_member(BytesIO(changed), row)
    row = hpb.Row('member', 0, len(changed), len(raw), crc32(changed), crc32(raw), 0)
    with pytest.raises(GameAssetError, match='expanded member CRC'):
        hpb.native_member(BytesIO(changed), row)


def test_speaker_and_relative_branch_survive_hese_message_growth():
    glyphs = b'ABcdef '
    table = (b'CSB\0\0\0\x01\0' + pack('<I', len(glyphs)) + bytes(20)
             + b''.join(bytes((glyph,)) + bytes(5) for glyph in glyphs))
    prefix = dialogue.envelope(table)
    header = b'HESE\0\0\x01\0\x40\0\0\0\0\0\0\0' + pack('<I', 1) + bytes(44)
    speaker = dialogue.SPEAKER + pack('<2H', 0x8000, 0)
    text = dialogue.MESSAGE + pack('<I4H', 2, 0x8001, 0x8002, 0x8003, 0)
    address = 8 + len(speaker) + len(text)
    branch = pack('<2I', 0x80000019, address)
    payload = header + branch + speaker + text + pack('<I', 0x80000001)
    raw = prefix + payload + bytes(-len(payload) % 32)
    config = {'variant': dialogue.VARIANT}
    codec = dialogue.HeseDialogue()
    original = codec.parse(raw, config)
    assert [(unit.source, unit.speaker) for unit in original.units] == [('Bcd', 'A')]
    translated = codec.render(original, {original.units[0].key: 'Bcdef Bcd'}, config)
    after = codec.parse(translated, config)
    assert [(unit.source, unit.speaker) for unit in after.units] == [('Bcdef Bcd', 'A')]
    assert dialogue.U32.unpack_from(translated, len(prefix) + 68)[0] == address + 12
