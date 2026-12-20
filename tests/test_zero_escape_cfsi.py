"""Synthetic fixtures for plain CFSI and ZTD subtitle/DDS projections."""
from io import BytesIO
from struct import pack

from PIL import Image
import pytest

from plugins.vn_zero_escape_cfsi.archive import CfsiArchive, VARIANT as ARCHIVE, directory
from plugins.vn_zero_escape_cfsi.dds import ZtdDds, VARIANT as DDS
from plugins.vn_zero_escape_cfsi.dialogue import ZtdSubtitles, VARIANT as SUBTITLES
from plugins.vn_zero_escape_cfsi.rtz import ENVELOPE, actor_names
from scriptneko.sdk import GameAssetError


def record(ident, text):
    body = text.encode('utf8')
    return pack('<II', ident, len(body)) + body


def container(dialogue, other):
    header = (b'\x02\x00\x01\x07raw.dat' + pack('<II', 0, len(other))
              + b'\x07locale/\x01\x0as00aa1.bin' + pack('<II', 1, len(dialogue)))
    return header + bytes(-len(header) % 16) + other + bytes(16 - len(other)) + dialogue


def test_speaker_projection_is_not_written_to_native_archive():
    raw = record(1, 'Source') + record(2, '')
    original = container(raw, b'unchanged')
    codec = CfsiArchive()
    source = BytesIO(original)
    archive_config = {'variant': ARCHIVE}
    subtitle_config = {'variant': SUBTITLES}
    index = codec.inspect(source, archive_config)
    key = index.members[1].key

    wrapped = BytesIO()
    codec.read_member(source, index, key, wrapped, archive_config)
    assert wrapped.getvalue().startswith(ENVELOPE)
    subtitles = ZtdSubtitles()
    parsed = subtitles.parse(wrapped.getvalue(), subtitle_config)
    assert [u.source for u in parsed.units] == ['Source']

    no_op = BytesIO()
    codec.rebuild(source, index, {key: BytesIO(wrapped.getvalue())}, no_op, archive_config)
    assert no_op.getvalue() == original

    rendered = subtitles.render(parsed, {parsed.units[0].key: 'Dłuższa treść'}, subtitle_config)
    out = BytesIO()
    codec.rebuild(source, index, {key: BytesIO(rendered)}, out, archive_config)
    slots, base, _ = directory(out)
    native = out.getvalue()
    assert native[base:base + slots[0].size] == b'unchanged'
    assert native[base + slots[1].offset:] == record(1, 'Dłuższa treść') + record(2, '')
    assert source.getvalue() == original
    with pytest.raises(GameAssetError, match='speaker metadata'):
        codec.rebuild(source, index, {key: BytesIO(raw)}, BytesIO(), archive_config)


def test_native_actor_names_require_unique_texture_label():
    assert actor_names((
        'chr/010/11_first_body.dds', 'chr/010/first_head.dds',
        'chr/020/021_second_00.dds', 'chr/020/022_third_00.dds',
    )) == {1: 'First'}


@pytest.mark.parametrize('compression', ('DXT1', 'DXT5'))
def test_dds_palette_edit_preserves_header_and_exact_selected_pixels(compression):
    with Image.new('RGBA', (4, 4)) as image:
        image.putdata([(255, 0, 0, 255), (0, 0, 255, 255)] * 8)
        stream = BytesIO()
        image.save(stream, format='DDS', pixel_format=compression)
    raw = bytearray(stream.getvalue())
    raw[28] = 1
    raw[88] = 0
    codec = ZtdDds()
    config = {'variant': DDS}
    original = codec.decode(bytes(raw), config)
    assert codec.encode(original, {}, config) == raw
    with Image.open(BytesIO(original.frames[0].png)) as before:
        before.putpixel((0, 0), before.getpixel((1, 0)))
        expected = before.tobytes()
        png = BytesIO()
        before.save(png, format='PNG')
    encoded = codec.encode(original, {'image': png.getvalue()}, config)
    assert encoded[:128] == raw[:128] and encoded != raw
    with Image.open(BytesIO(codec.decode(encoded, config).frames[0].png)) as decoded:
        assert decoded.tobytes() == expected

def test_rtz_ties_literal_subtitle_to_literal_actor_slot():
    import gzip

    from plugins.vn_zero_escape_cfsi.rtz import SUBTITLE_WRAPPER, subtitle_calls

    def function(ident, arity, body):
        return pack('<I4B', ident, 0, arity, 1, len(body)) + body

    wrapper = bytes.fromhex('17005417015417025463')
    call = bytes.fromhex('0b22540b22540b07540e01000000170052000004')
    native = (b'\x00\x00\x00\x00\x01' + pack('<IB', SUBTITLE_WRAPPER, 1)
              + function(SUBTITLE_WRAPPER, 4, wrapper) + function(0, 0, call))
    compressed = pack('<I', len(native)) + gzip.compress(native)
    assert tuple(subtitle_calls(compressed)) == ((34, 7),)

def test_large_dds_projection_reassembles_only_changed_tile(monkeypatch):
    from plugins.vn_zero_escape_cfsi import dds

    monkeypatch.setattr(dds, 'SINGLE_FRAME_PIXELS', 16)
    monkeypatch.setattr(dds, 'TILE', 4)
    stream = BytesIO()
    with Image.new('RGBA', (8, 4), (255, 0, 0, 255)) as image:
        image.save(stream, format='DDS')
    raw = bytearray(stream.getvalue())
    raw[28] = 1
    codec = ZtdDds()
    config = {'variant': DDS}
    original = codec.decode(bytes(raw), config)
    first, second = original.frames
    assert (first.frame_id, second.frame_id) == ('tile-0-0', 'tile-4-0')
    png = BytesIO()
    with Image.new('RGBA', (4, 4), (0, 0, 255, 255)) as image:
        image.save(png, format='PNG')
    native = codec.encode(original, {second.frame_id: png.getvalue()}, config)
    new_first, new_second = codec.decode(native, config).frames
    assert new_first == first and new_second != second
    with Image.open(BytesIO(new_second.png)) as image:
        assert image.getpixel((0, 0)) == (0, 0, 255, 255)
