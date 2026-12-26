# SPDX-License-Identifier: GPL-3.0-only
"""Artificial KAG data, independent of commercial releases."""
from codecs import BOM_UTF16_LE
from dataclasses import replace
from io import BytesIO

import pytest
from PIL import Image

from plugins.vn_kirikiri import kag_collage, kag_labels, kag_unicode, seven_days_jpeg as jpeg, tlg5
from plugins.vn_kirikiri.scenario import KagScenario
from scriptneko.sdk import FormatError, GameAssetError, decode_png_rgba, encode_rgba_png


def config(dialect='plain'):
    return {'variant': kag_unicode.VARIANT, 'dialect': dialect}


@pytest.mark.parametrize('dialect,text', [
    ('plain', '*start\r\n;comment\r\n\\\r\nHello[p]\r\n'),
    ('labels', '*start\r\n【春】[r]\r\n「Good morning」[p]\r\n'),
    ('roles', '*start\r\n晴子[m][k]「Hello」[r][me]\r\n'),
    ('wrap', '*start\r\n[wrap text="Good"]Good [wrap text="night"]night[r]\r\n'),
])
def test_wide_reparse_preserves_sources_and_authored_labels(dialect, text, monkeypatch):
    fmt = KagScenario()
    cfg = config(dialect)
    raw = text.encode('cp932')
    if dialect in ('labels', 'roles'):
        # Layout guards are intentionally edition-specific. Authorize only
        # the two exact test layouts in this test's isolated module state.
        pins = []
        with pytest.raises(FormatError):
            fmt.parse(raw, cfg)
        for encoding, data in [('cp932', raw), ('utf-16-le', BOM_UTF16_LE + text.encode('utf-16-le'))]:
            base = fmt.parse(data, {'variant': 'kag-text-v1', 'encoding': encoding})
            if dialect == 'labels':
                pins.append(kag_labels._structure(base)[0])
            else:
                hidden, _ = kag_collage._classify(base, 'collage')
                pins.append(kag_collage._fingerprint(base, hidden))
        if dialect == 'labels':
            monkeypatch.setattr(kag_labels, '_LAYOUT_SHA256', pins[0])
            monkeypatch.setattr(kag_labels, '_UTF16_LAYOUT_SHA256', pins[1])
        else:
            monkeypatch.setattr(kag_collage, '_LAYOUTS', (('', 'collage', *pins),))
    doc = fmt.parse(raw, cfg)
    unit, = doc.units
    if dialect in ('labels', 'roles'):
        assert unit.speaker == ('春' if dialect == 'labels' else '晴子')
    assert fmt.render(doc, {unit.key: unit.source}, cfg) == raw
    assert not fmt.render(doc, {unit.key: 'Hello'}, cfg).startswith(BOM_UTF16_LE)
    target = 'Łódź ğ ไทย عربي'
    modified = fmt.render(doc, {unit.key: target}, cfg)
    assert modified.startswith(BOM_UTF16_LE)
    fresh = fmt.parse(modified, cfg)
    assert fresh.units == (replace(unit, source=target),)
    assert fmt.render(fresh, {}, cfg) == modified
    second = fmt.render(fresh, {unit.key: 'Again'}, cfg)
    assert second.startswith(BOM_UTF16_LE)
    assert fmt.parse(second, cfg).units == (replace(unit, source='Again'),)
    if dialect == 'plain':
        assert modified.decode('utf-16') == text.replace('Hello', target)


def test_command_lookalike_is_escaped_literal_text():
    fmt = KagScenario()
    doc = fmt.parse(b'Hello[p]\r\n', config())
    value = '[jump target=*test]'
    changed = fmt.render(doc, {doc.units[0].key: value}, config())
    assert changed == b'[[jump target=*test][p]\r\n'
    assert fmt.parse(changed, config()).units == (replace(doc.units[0], source=value),)


@pytest.mark.parametrize('value', ['', 'Bad\\', '\n@jump', '\0', '\ufeff', '\ud800'])
def test_invalid_translations_rejected(value):
    fmt = KagScenario()
    doc = fmt.parse(b'Hello[p]\r\n', config())
    with pytest.raises(FormatError):
        fmt.render(doc, {doc.units[0].key: value}, config())


@pytest.mark.parametrize('raw', [
    b'\xfe\xfe\x01', b'\xef\xbb\xbfX', b'\xfe\xff\x00X', b'\xff\xfeX',
    b'\xff\xfe\x00\x00A\x00', b'X\x00', b'\x81', b'\xfa\x40[p]', b'',
])
def test_bad_or_non_roundtripping_source(raw):
    with pytest.raises(FormatError):
        kag_unicode.parse(raw, config())


def test_altered_snapshot_and_invalid_configs_fail():
    fmt = KagScenario()
    doc = fmt.parse(b'Good[p]\r\n', config())
    for bad in [replace(doc, units=()), replace(doc, raw=b'Bad[p]\r\n'), replace(doc, state=None)]:
        with pytest.raises(FormatError):
            fmt.render(bad, {}, config())
    for cfg in [config('unknown'), config([]), {**config(), 'encoding': 'utf-8'}]:
        with pytest.raises(FormatError):
            kag_unicode.parse(doc.raw, cfg)


def test_tlg_opaque_sds_never_switches_blending_or_drops_transparency():
    pixels = b'\x12\x34\x56\xff' * 4
    src = tlg5.Native(2, 2, 2, True, pixels, 3)
    raw = tlg5.encode(src, pixels, opaque=True)
    assert raw.endswith(tlg5.OPAQUE)
    cfg = {'variant': tlg5.OPAQUE_VARIANT}
    codec = tlg5.Tlg5Rgba()
    image = codec.decode(raw, cfg)
    assert decode_png_rgba(image.frames[0].png) == (2, 2, pixels)
    assert codec.encode(image, {}, cfg) == raw
    other = b'\xde\xad\xbe\xff' * 4
    modified = codec.encode(image, {'image': encode_rgba_png(2, 2, other)}, cfg)
    assert modified.endswith(tlg5.OPAQUE)
    assert tlg5.decode(modified, opaque=True).pixels == other
    with pytest.raises(GameAssetError):
        codec.encode(image, {'image': encode_rgba_png(2, 2, bytes(16))}, cfg)
    for wrong in [raw + b'\0', raw[:-len(tlg5.OPAQUE)] + tlg5.ADDALPHA, raw[15:]]:
        with pytest.raises(GameAssetError):
            codec.decode(wrong, cfg)
    with pytest.raises(GameAssetError):
        tlg5.decode(raw, additive=True)


def test_native_grayscale_jpeg_preserves_layout_and_rejects_color():
    f = BytesIO()
    with Image.new('L', (32, 16), 180) as canvas:
        canvas.save(f, format='JPEG')
    raw = f.getvalue()
    a = jpeg.layout(raw, kag=True)
    assert a[0].mode == 'L'
    with pytest.raises(GameAssetError):
        jpeg.layout(raw)
    black = b'\0\0\0\xff' * 512
    new = jpeg.build(raw, black, kag=True)
    assert new != raw and jpeg.layout(new, kag=True) == a
    for invalid in [b'\0\0\xff\xff' * 512, bytes(2048)]:
        with pytest.raises(GameAssetError):
            jpeg.build(raw, invalid, kag=True)
