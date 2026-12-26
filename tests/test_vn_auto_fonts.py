"""Synthetic OpenType metadata only, without invoking a font renderer."""

from contextlib import contextmanager
from io import BytesIO
from struct import pack

import pytest

from scriptneko.vn_auto import fonts


def _format4(*points, indirect=False, missing=False):
    points = sorted(points)
    count = len(points) + 1
    ends = b''.join(pack('>H', c) for c in [*points, 0xffff])
    if indirect:
        delta = pack('>H', 1) * count
        ranges = pack('>H', 2 * count) * len(points) + bytes(2)
        glyphs = pack('>H', 0 if missing else 1) * len(points)
    else:
        delta = b''.join(pack('>H', (1 - c) & 0xffff) for c in points) + pack('>H', 1)
        ranges = bytes(2 * count)
        glyphs = b''
    return (pack('>7H', 4, 16 + 8 * count + len(glyphs), 0, count * 2, 0, 0, 0)
            + ends + bytes(2) + ends + delta + ranges + glyphs)


def _format12(*groups):
    return (pack('>HHIII', 12, 0, 16 + 12 * len(groups), 0, len(groups))
            + b''.join(pack('>III', *group) for group in groups))


def _font(*maps, otf=False):
    index = pack('>HH', 0, len(maps))
    data = b''
    for platform, encoding, submap in maps:
        index += pack('>HHI', platform, encoding, 4 + len(maps) * 8 + len(data))
        data += submap
    head = bytes(12) + pack('>I', 0x5f0f3cf5) + bytes(38)
    maxp = pack('>IH', 0x5000 if otf else 0x10000, 256) + (b'' if otf else bytes(26))
    directory = pack('>4sH6x', b'OTTO' if otf else b'\0\1\0\0', 3)
    body = b''
    for tag, block in ((b'head', head), (b'maxp', maxp), (b'cmap', index + data)):
        directory += pack('>4sIII', tag, 0, 60 + len(body), len(block))
        body += block
    return directory + body


@pytest.fixture
def probe(monkeypatch):
    @contextmanager
    def open_raw(root, path):
        with BytesIO(root[path]) as stream:
            yield stream

    monkeypatch.setattr(fonts, 'open_readonly', open_raw)
    monkeypatch.setattr(fonts, 'file_identity', lambda stream: {'size': len(stream.getbuffer())})

    def run(raw, sample='A'):
        return fonts.inspect_fonts({'face.ttf': raw}, {'face.ttf': 'face.ttf'}, sample, lambda: None)
    return run


def test_loose_fonts_include_only_unicode_maps_and_same_font_sample(tmp_path):
    (tmp_path / 'Fonts').mkdir()
    files = {'Fonts/A.TtF': _font((3, 1, _format4(65, ord('ł')))),
             'B.otf': _font((0, 4, _format12((65, 65, 4))), otf=True),
             'C.ttf': _font((3, 0, _format4(65, ord('ł')))),
             'other.ttc': b'TTC', 'broken.ttf': b'bad', 'label.txt': b'test'}
    for path, block in files.items():
        (tmp_path / path).write_bytes(block)
    files['gone.ttf'] = None
    paths = {name.casefold(): name for name in files}
    assert fonts.inspect_fonts(tmp_path, paths, 'łAA', lambda: None) == dict(found=5, checked=2, covered=1)
    assert fonts.inspect_fonts(tmp_path, paths, 'Ał ', lambda: None) == dict(found=5, checked=2, covered=0)


@pytest.mark.parametrize('indirect', [False, True])
def test_bmp_mapping_checks_all_points_and_applies_deltas(probe, indirect):
    face = _font((0, 3, _format4(32, 65, ord('語'), indirect=indirect)))
    assert probe(face, '語 A') == dict(found=1, checked=1, covered=1)
    assert probe(face, '語 B') == dict(found=1, checked=1, covered=0)
    assert probe(face, '😀')['covered'] == 0


def test_zero_in_glyph_array_is_missing_even_with_delta(probe):
    face = _font((3, 1, _format4(65, indirect=True, missing=True)))
    assert probe(face) == dict(found=1, checked=1, covered=0)


def test_one_full_unicode_map_takes_precedence_over_bmp_union(probe):
    face = _font((3, 1, _format4(65)), (3, 10, _format12((0x1f600, 0x1f605, 2))), otf=True)
    assert probe(face, '😀😃') == dict(found=1, checked=1, covered=1)
    assert probe(face, '😀A') == dict(found=1, checked=1, covered=0)


@pytest.mark.parametrize('raw', [
    _font((3, 10, _format12((65, 66, 255)))),
    _font((3, 10, _format12((65, 66, 1), (66, 69, 3)))),
    _font((3, 10, _format12((65, 64, 1)))),
    _font((3, 10, _format12((65, 65, 2))[:-1])),
    _font((3, 1, _format4(65, indirect=True)[:-1])),
    _font((3, 1, _format4(65)), (3, 1, _format4(65))),
    _font((1, 0, _format4(65))),
    _font((3, 1, _format4(65)))[:-1],
    b'OTTO' + b'\xff' * 12,
    b'ttcf' + b'\0' * 16,
])
def test_bad_or_unsupported_font_never_indicates_missing_glyphs(probe, raw):
    assert probe(raw) == dict(found=1, checked=0, covered=0)


@pytest.mark.parametrize('sample', [None, '', 'X' * 129])
def test_no_usable_sample_counts_names_only(monkeypatch, sample):
    monkeypatch.setattr(fonts, 'open_readonly', lambda *_: pytest.fail('must not open fonts'))
    assert fonts.inspect_fonts(None, {'a.ttf': 'a.ttf'}, sample, lambda: None) == dict(found=1, checked=0, covered=0)


def test_limits_count_all_names_and_never_consume_cancellation(monkeypatch):
    opened = []

    @contextmanager
    def missing(root, path):
        opened.append(path)
        raise OSError
        yield

    monkeypatch.setattr(fonts, 'open_readonly', missing)
    paths = {f'{i}.ttf': f'{i}.ttf' for i in range(90)}
    assert fonts.inspect_fonts(None, paths, 'A', lambda: None) == dict(found=90, checked=0, covered=0)
    assert len(opened) == fonts._MAX_FONTS

    def cancel():
        raise InterruptedError

    with pytest.raises(InterruptedError):
        fonts.inspect_fonts(None, paths, 'A', cancel)
