# SPDX-License-Identifier: GPL-3.0-only
"""Artificial 16 x 8200 scrolls with the same baseline color model as the Nora atlas."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO

from PIL import Image
import pytest

from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png
from plugins.vn_kirikiri import nora_atlas as atlas
from plugins.vn_kirikiri.seven_days_jpeg import SevenDaysJpeg, header


def _sha(data):
    return sha256(data).hexdigest()


def _jpeg(optimize):
    stream = BytesIO()
    with Image.new('RGB', (16, 8200), (26, 81, 117)) as image:
        for i in range(0, 8200, 256):
            image.paste((i % 256, 150, 36), (2, i, 13, i + 6))
        image.save(stream, format='JPEG', optimize=optimize, quality=91, subsampling=0)
    return stream.getvalue()


@pytest.fixture
def sample(monkeypatch):
    raw = _jpeg(True)
    standard = _jpeg(False)
    prefix = raw.index(b'\xff\xc4')
    assert raw[:prefix] == standard[:prefix]
    monkeypatch.setattr(atlas, '_STOCK', _sha(raw))
    monkeypatch.setattr(atlas, '_WIDTH', 16)
    monkeypatch.setattr(atlas, '_HEIGHT', 8200)
    monkeypatch.setattr(atlas, '_PREFIX', prefix)
    for name, blob in (('_ORIGINAL', raw), ('_EXPORT', standard)):
        size = blob.index(atlas._SOS) + len(atlas._SOS)
        monkeypatch.setattr(atlas, name, (size, _sha(blob[:size])))
    codec = SevenDaysJpeg()
    cfg = codec.nora_atlas_config(raw)
    return codec, cfg, codec.decode(raw, cfg)


def _solid(frame, color):
    return encode_rgba_png(frame.width, frame.height, color * (frame.width * frame.height))


def test_noop_preserves_full_native_bytes(sample):
    codec, cfg, document = sample
    assert len(document.frames) == 5 and document.frames[-1].height == 8
    assert codec.encode(document, {}, cfg) == document.raw
    assert codec.encode(document, {f.frame_id: f.png for f in document.frames}, cfg) == document.raw


def test_edit_distinct_edge_tiles_and_verify_color_metadata_and_pixels(sample):
    codec, cfg, document = sample
    first, last = document.frames[0], document.frames[-1]
    replacements = {first.frame_id: _solid(first, b'\0\0\0\xff'), last.frame_id: _solid(last, b'\xff' * 4)}
    edited = codec.encode(document, replacements, cfg)
    assert edited != document.raw
    assert header(document.raw)[0] == header(edited)[0]
    atlas.verify_edit(document.raw, edited)
    fresh = codec.decode(edited, cfg)
    for before, after in zip(document.frames, fresh.frames, strict=True):
        assert after.png == replacements.get(before.frame_id, before.png)
    assert codec.encode(fresh, {}, cfg) == edited
    with pytest.raises(GameAssetError):
        codec.encode(fresh, {first.frame_id: first.png}, cfg)


def test_disjoint_regions_preserve_interior_blocks_and_other_tiles(sample):
    codec, cfg, doc = sample
    frame = doc.frames[1]
    w, h, rgba = decode_png_rgba(frame.png)
    pixels = bytearray(rgba)
    pixels[:4] = b'\xff\0\xff\xff'
    pixels[-4:] = b'\0\xff\0\xff'
    edits = {frame.frame_id: encode_rgba_png(w, h, bytes(pixels))}
    after = codec.decode(codec.encode(doc, edits, cfg), cfg)
    for n, (old, new) in enumerate(zip(doc.frames, after.frames, strict=True)):
        if n != 1:
            assert old.png == new.png
        else:
            actual = decode_png_rgba(new.png)[2]
            assert actual[8 * w * 4:-8 * w * 4] == rgba[8 * w * 4:-8 * w * 4]
            assert actual != rgba


def test_corrupt_native_and_snapshots(sample):
    codec, cfg, doc = sample
    first = doc.frames[0]
    with pytest.raises(GameAssetError):
        codec.encode(replace(doc, frames=doc.frames[:-1]), {}, cfg)
    with pytest.raises(GameAssetError):
        codec.encode(doc, {'bad': first.png}, cfg)
    with pytest.raises(GameAssetError):
        codec.encode(doc, {first.frame_id: _solid(first, b'\0' * 4)}, cfg)
    with pytest.raises(GameAssetError):
        codec.encode(doc, {first.frame_id: doc.frames[-1].png}, cfg)
    with pytest.raises(GameAssetError):
        codec.nora_atlas_config(doc.raw + b'\0')
    with pytest.raises(GameAssetError):
        codec.decode(doc.raw, dict(cfg, locale='ja'))
    edited = codec.encode(doc, {first.frame_id: _solid(first, b'\xff' * 4)}, cfg)
    for corrupt in (edited[:-2], edited[:-6] + b'\xff\xd9', edited + b'\xff\xd9',
                    edited[:15] + bytes([edited[15] ^ 1]) + edited[16:],
                    edited[:-2] + b'\0\xff\xd9', edited[:-2] + b'\xff\xd0\xff\xd9'):
        with pytest.raises(GameAssetError):
            atlas.verify_edit(doc.raw, corrupt)
    with pytest.raises(GameAssetError):
        atlas.verify_edit(edited, doc.raw)


def test_nonstock_never_auto_qualified():
    codec = SevenDaysJpeg()
    with pytest.raises(GameAssetError):
        codec.nora_atlas_config(_jpeg(True))
    with pytest.raises(GameAssetError):
        codec.decode(_jpeg(False), atlas.CONFIG)
