from struct import pack

import pytest

from plugins.vn_unity_container.hatoful_dialogue import HatofulDialogue, VARIANT as HATOFUL
from plugins.vn_unity_container.root_letter_dialogue import (COLUMN, FIELDS, FOOTER, MARKER,
    ROW, U32, RootLetterDialogue, VARIANT as TEXT, table)
from plugins.vn_unity_container.root_letter_texture import (MARKER as IMAGE_MAGIC, PROJECT,
    RootLetterTexture, VARIANT as IMAGE)
from scriptneko.sdk import FormatError, GameAssetError, decode_png_rgba, encode_rgba_png


def sample_table():
    # Both rows share the same original text and source speaker strings.
    pool = b'\0Voice-1\0Tester\0Original\0'
    rows = ROW.pack(5, 0, 1, 9, 16) + ROW.pack(6, 0, 1, 9, 16)
    fields = b''.join(COLUMN.pack(*row) for row in FIELDS)
    header = FOOTER.pack(*MARKER, 0, 2, ROW.size, len(rows), len(FIELDS), len(rows) + len(fields), 4, 1, 0, 0, 0, 0)
    body = rows + fields + pool
    body += bytes(-len(body) % 16) + header
    return U32.pack(6) + b'Sample\0\0' + U32.pack(len(body)) + body + bytes(4)


def test_root_letter_growing_one_dialogue_keeps_shared_source_string_and_actor():
    raw = sample_table()
    codec, config = RootLetterDialogue(), {'variant': TEXT}
    d = codec.parse(raw, config)
    assert [(u.key, u.source, u.speaker) for u in d.units] == [
        ('text-5', 'Original', 'Tester'), ('text-6', 'Original', 'Tester')]
    assert codec.render(d, {}, config) == raw
    changed = codec.render(d, {'text-5': 'Test translation\nwith a new line'}, config)
    units, new_table = table(changed)
    assert [u.source for u in units] == ['Test translation\nwith a new line', 'Original']
    assert new_table.body[0:24] == table(raw)[1].body[0:24]
    assert all(u.speaker == 'Tester' for u in units)


def test_root_letter_argb_edit_preserves_native_orientation_and_other_mip():
    argb = bytes((255, 1, 2, 3, 255, 4, 5, 6, 255, 7, 8, 9, 255, 10, 11, 12))
    lower_mip = bytes((255, 20, 30, 40))
    raw = PROJECT.pack(IMAGE_MAGIC, 2, 2, 5, 2) + argb + lower_mip
    codec, config = RootLetterTexture(), {'variant': IMAGE}
    d = codec.decode(raw, config)
    w, h, rgba = decode_png_rgba(d.frames[0].png)
    assert (w, h, rgba[:4]) == (2, 2, bytes((7, 8, 9, 255)))
    replaced = encode_rgba_png(w, h, bytes((40, 80, 120, 255)) + rgba[4:])
    result = codec.encode(d, {d.frames[0].frame_id: replaced}, config)
    assert result[:PROJECT.size] == raw[:PROJECT.size] and result[-4:] == lower_mip
    assert codec.decode(result, config).frames[1] == d.frames[1]
    assert codec.encode(d, {}, config) == raw


def test_root_letter_rgb24_does_not_add_unrepresentable_transparency():
    raw = PROJECT.pack(IMAGE_MAGIC, 1, 1, 3, 1) + bytes((1, 2, 3))
    codec, config = RootLetterTexture(), {'variant': IMAGE}
    document = codec.decode(raw, config)
    png = encode_rgba_png(1, 1, bytes((1, 2, 3, 7)))
    with pytest.raises(GameAssetError, match='cannot introduce alpha'):
        codec.encode(document, {document.frames[0].frame_id: png}, config)


def test_v15_rgb565_exact_color_replacement_preserves_packed_layout():
    raw = PROJECT.pack(IMAGE_MAGIC, 2, 1, 7, 1) + pack('<2H', 0xf800, 0x07e0)
    codec, config = RootLetterTexture(), {'variant': IMAGE}
    d = codec.decode(raw, config)
    assert decode_png_rgba(d.frames[0].png)[2] == bytes((255, 0, 0, 255, 0, 255, 0, 255))
    png = encode_rgba_png(2, 1, bytes((0, 0, 255, 255, 0, 255, 0, 255)))
    assert codec.encode(d, {d.frames[0].frame_id: png}, config)[PROJECT.size:] == pack('<2H', 31, 0x07e0)


def test_hatoful_explicit_role_fields_survive_translation():
    body = (b'{otome:01:Tester:1};One line\r\n'
            b'{bbl:02:event:NARATOR:2};Another line %dmg1%\r\n'
            b'{bbl:02:event:$namef:3};The player speaks\r\n')
    raw = U32.pack(6) + b'Sample\0\0' + U32.pack(len(body)) + body + bytes(-len(body) % 4 + 4)
    codec, config = HatofulDialogue(), {'variant': HATOFUL}
    d = codec.parse(raw, config)
    assert [u.speaker for u in d.units] == ['Tester', None, '$namef']
    result = codec.render(d, {d.units[0].key: 'A longer replacement'}, config)
    assert [u.speaker for u in codec.parse(result, config).units] == ['Tester', None, '$namef']
    assert '%dmg1%' in codec.parse(result, config).units[1].source
    with pytest.raises(FormatError, match='ordered inline controls'):
        codec.render(d, {d.units[1].key: 'Missing variable'}, config)
