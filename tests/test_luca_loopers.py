from struct import pack

import pytest

from plugins.vn_luca.cz import CzImageCodec, LOOPERS_CZ0
from plugins.vn_luca.loopers_dialogue import LoopersDialogue, VARIANT, project, records, unpack
from plugins.vn_luca.loopers_story import bookmarks, relocate_bookmarks
from plugins.vn_luca.voice_dialogue import cross_calls
from plugins.vn_luca.voice_story import rewrite_explicit_calls, update_bookmarks
from scriptneko.sdk import FormatError, GameAssetError, decode_png_rgba, encode_rgba_png


def command(op, params=b''):
    size = 4 + len(params)
    return pack('<HBB', size, op, 0) + params + bytes(size % 2)


def wide_text(text):
    return pack('<H', len(text)) + text.encode('utf-16-le') + bytes(2)


def message(voice, text):
    encoded = text.encode('utf8')
    return command(36, pack('<H', voice) + wide_text('Test')
                   + pack('<H', 65536 - len(encoded)) + encoded + bytes(1) + wide_text('Test'))


def roster():
    names = b'Tester\0Tester\0Tester\0Other\0Other\0Other\0'
    return pack('<I', 2) + names + pack('<II2BI2H', 1, 2, 0, 0, 4, 1, 3)


def test_loopers_growth_relocates_branch_without_assigning_ambiguous_voice():
    start = message(1, 'Sample')
    second = message(2, 'Group')
    branch = command(15, pack('<I', len(start) + 8))
    data = project(start + branch + second + command(25), roster())
    codec, config = LoopersDialogue(), {'variant': VARIANT}
    doc = codec.parse(data, config)
    assert [(u.source, u.speaker) for u in doc.units] == [('Sample', 'Tester'), ('Group', None)]
    assert codec.render(doc, {}, config) == data
    with pytest.raises(FormatError, match='inline control'):
        codec.render(doc, {doc.units[0].key: '$Command'}, config)
    target = 'Much longer sample'
    output = codec.render(doc, {doc.units[0].key: target}, config)
    fresh = codec.parse(output, config)
    assert fresh.units[0].source == target and fresh.units[0].speaker == 'Tester'
    _, native, _ = unpack(output)
    where = records(native)
    assert fresh.state[1][where[1].offset][1] == where[2].offset
    assert where[2].offset != len(start) + 8


def test_loopers_bookmarks_relocate_by_native_command_boundary():
    line = b'Z00:0,z01:18,'
    assert relocate_bookmarks(line, {0: 0, 18: 34}) == b'Z00:0,z01:34,'
    with pytest.raises(GameAssetError, match='command boundary'):
        relocate_bookmarks(line, {0: 0})
    table = b'\r\n' + line + b'\r\n'
    native = b'LZW\0' + pack('<I', len(table)) + CzImageCodec()._pack(table)
    assert bookmarks(native) == [b'', line, b'']


def test_cz_large_image_fallback_rebuilds_independent_dictionary_chunks():
    pixels = bytes(range(256)) * 513
    codec = CzImageCodec()
    stored = codec._pack_compact(pixels, len(pixels))
    assert len(stored) < len(pixels)
    assert codec._expand(stored, len(pixels)) == pixels


def test_luca_explicit_cross_call_keeps_same_workspace_projection_after_growth():
    name = b'example'
    raw = command(22, bytes(2) + pack('<H', 65536 - len(name)) + name + bytes(1) + pack('<I', 18))
    normalize = rewrite_explicit_calls(raw, {'example': {18: 2}})
    rebuilt = rewrite_explicit_calls(raw, {'example': {18: 36}})
    assert next(cross_calls(rebuilt, records(rebuilt)))[2] == 36
    assert normalize == rewrite_explicit_calls(rebuilt, {'example': {36: 2}})
    assert update_bookmarks(b'Native:18(7),', {18: 36}) == b'Native:36(7),'


@pytest.mark.parametrize('depth', [8, 248])
def test_loopers_cz0_padded_indexed_texture_round_trips_exactly(depth):
    header = b'CZ0\0' + pack('<IHHH', 512, 2, 1, depth) + bytes(498)
    palette = bytes((3, 4, 5, 12, 3, 4, 5, 24)) + bytes((3, 4, 5, 0)) * 254
    raw = header + palette + bytes((0, 1))
    codec = CzImageCodec()
    cfg = {'variant': LOOPERS_CZ0}
    doc = codec.decode(raw, cfg)
    assert decode_png_rgba(doc.frames[0].png)[2] == bytes((3, 4, 5, 12, 3, 4, 5, 24))
    assert codec.encode(doc, {}, cfg) == raw
    target = bytes((3, 4, 5, 24)) * 2
    edit = codec.encode(doc, {'canvas': encode_rgba_png(2, 1, target)}, cfg)
    assert edit[:512] == header
    assert decode_png_rgba(codec.decode(edit, cfg).frames[0].png)[2] == target
