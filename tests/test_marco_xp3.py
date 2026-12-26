"""Synthetic XP3 directories. No producer literal or game-derived content."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from struct import pack
import zlib

import pytest

from plugins.vn_kirikiri import locale_xp3 as loc, marco
from plugins.vn_kirikiri.archive import CHAIN_VARIANT, MAGIC, XP3ArchiveCodec
from plugins.vn_kirikiri.scenario import KagScenario
from scriptneko.sdk import GameAssetError
from scriptneko.vn_auto import kiri_locales
from scriptneko.vn_auto.scan import scan, validate_plan
from test_marco_plain import _psb, _scenario
from test_rewrite_xp3 import chunk
from test_vn_auto_catalogue import providers
from test_vn_auto_xp3_plain import NEW_PNG, PNG


def archive(monkeypatch, *, tag=None, wrong=False, time_size=8):
    marker = b't' * 910
    payload, directory = bytearray(marker), bytearray()
    scn = _psb(_scenario())
    for i, (name, data) in enumerate((('x' * 356, marker), ('demo.scn', scn), ('a.png', PNG))):
        n = len(data)
        name_bytes = name.encode('utf-16-le') + b'\0\0'
        info = pack('<IQQH', 0x80000000 if i else 0, n, n, len(name)) + name_bytes
        if not i:
            segment = pack('<IQQQ', 0, 88, 157, 157)
        else:
            amount = n - int(wrong and i == 2)
            segment = pack('<IQQQ', 0, 40 + len(payload), amount, amount)
            payload.extend(data)
        children = chunk(b'time', b't' * time_size) if i else b''
        children += chunk(b'adlr', pack('<I', zlib.adler32(data)))
        children += chunk(b'segm', segment) + chunk(b'info', info)
        entry = chunk(b'File', children)
        if not i:
            notice = sha256(entry).hexdigest()
        directory.extend(entry)
    if tag:
        directory.extend(chunk(*tag))
    header = MAGIC + pack('<QI', 23, 0) + pack('<BQQ', 128, 0, 40 + len(payload))
    data = header + bytes(payload) + pack('<BQ', 0, len(directory)) + bytes(directory)
    signature = XP3ArchiveCodec()._native_metadata(BytesIO(data), variant=CHAIN_VARIANT)[2].hex()
    slot = loc.Slot('marco', 'patch', 'patch.xp3', len(data), 3, 1, signature, sha256(data).hexdigest())
    monkeypatch.setattr(loc, 'LONG_NOTICE', notice)
    monkeypatch.setattr(loc, 'AUTHOR_NOTICES', frozenset((notice,)))
    monkeypatch.setattr(loc, 'MARKER', sha256(marker).hexdigest())
    monkeypatch.setattr(loc, 'VARIANTS', {slot.variant: slot})
    return data, slot, scn


@pytest.mark.parametrize('tag,length', [(b'Hxv4', 14), (b'sen:', 40), (b'eliF', 22),
                                        (b'hnfn', 20), (b'yuzu', 18), (None, 0)])
def test_census_does_not_authorize_payload(monkeypatch, tmp_path, tag, length):
    data, slot, _ = archive(monkeypatch, tag=(tag, bytes(length)) if tag else None)
    codec = XP3ArchiveCodec()
    family = (tag or b'File').decode()
    assert codec.author_directory(BytesIO(data)) == {
        'family': family, 'members': 2, 'timed': 2, 'fields': int(bool(tag))}
    (tmp_path / 'data.xp3').write_bytes(data)
    outcome = scan(tmp_path, providers, source_locale='ja', target_locale='pl')
    assert not outcome.profile and not outcome.evidence
    assert outcome.public()['xp3_notes'] == ['notice']
    assert outcome.public()['xp3_indexes'] == [family]
    if tag:
        with pytest.raises(GameAssetError):
            codec.inspect(BytesIO(data), {'variant': slot.variant})
    with pytest.raises(GameAssetError):
        codec.inspect(BytesIO(data), {'variant': CHAIN_VARIANT})


@pytest.mark.parametrize('bad', [{'wrong': True}, {'time_size': 7}, {'tag': (b'evil', bytes(14))},
                                 {'tag': (b'Hxv4', bytes(15))}, {'tag': (b'hnfn', bytes(21))}])
def test_malformed_census_and_member_lengths_fail_closed(monkeypatch, bad):
    data, slot, _ = archive(monkeypatch, **bad)
    codec = XP3ArchiveCodec()
    assert codec.author_directory(BytesIO(data)) is None
    with pytest.raises(GameAssetError):
        codec.inspect(BytesIO(data), {'variant': slot.variant})


def test_mixed_archive_and_replay(monkeypatch):
    data, slot, scn = archive(monkeypatch)
    cfg = {'variant': slot.variant}
    source = BytesIO(data)
    codec = XP3ArchiveCodec()
    index = codec.inspect(source, cfg)
    assert [m.name for m in index.members] == ['demo.scn', 'a.png']
    with pytest.raises(GameAssetError):
        codec.read_member(source, index, 'member-000000', BytesIO(), cfg)
    altered = data[:41] + b'x' + data[42:]
    assert codec.author_directory(BytesIO(altered)) is None
    with pytest.raises(GameAssetError):
        codec.inspect(BytesIO(altered), cfg)
    out = BytesIO()
    codec.rebuild(source, index, {}, out, cfg)
    assert out.getvalue() == data
    settings = marco.config('en')
    assert KagScenario().validate_config(settings) is None
    doc = marco.parse(scn, settings)
    edited = marco.render(doc, {doc.units[0].key: 'Gdzie jest łódź?'}, settings)
    out = BytesIO()
    codec.rebuild(source, index, {'member-000001': BytesIO(edited), 'member-000002': BytesIO(NEW_PNG)}, out, cfg)
    fresh = XP3ArchiveCodec()
    rebuilt = fresh.inspect(out, cfg)
    for old, new, expected in zip(index.members, rebuilt.members, (edited, NEW_PNG), strict=True):
        assert old.state.chunks[0] == new.state.chunks[0]
        body = BytesIO()
        fresh.read_member(out, rebuilt, new.key, body, cfg)
        assert body.getvalue() == expected
    assert source.getvalue() == data
    bad = _scenario()
    bad['hash'] = 'altered'
    with pytest.raises(GameAssetError):
        codec.rebuild(source, index, {'member-000001': BytesIO(_psb(bad))}, BytesIO(), cfg)


def test_scanner_plan_and_rejection_of_other_languages(monkeypatch, tmp_path):
    data, slot, _ = archive(monkeypatch)
    (tmp_path / 'patch.xp3').write_bytes(data)
    monkeypatch.setattr(kiri_locales, '_MARCO', {slot.path: slot.digest})
    monkeypatch.setattr(kiri_locales, 'choose', lambda *a: {slot.path: slot})
    r = scan(tmp_path, providers, source_locale='en', target_locale='pl')
    assert r.profile and validate_plan(r.profile) == ('vn_kirikiri',)
    assert (r.lines, r.speaker_lines, r.images) == (4, 1, 1)
    assert r.profile.source_locales == ('en',)
    assert r.evidence[0]['noop_sha256'] == slot.digest != r.evidence[0]['edited_sha256']
    with pytest.raises(GameAssetError):
        validate_plan(replace(r.profile, source_locales=('ja',)))
    with pytest.raises(GameAssetError):
        validate_plan(replace(r.profile, sources=(replace(r.profile.sources[0], sha256='0' * 64),)))


def test_scrolling_canvas_is_scoped_to_marco():
    from PIL import Image
    from plugins.vn_kirikiri.seven_days_jpeg import layout
    for width in (3840, 3841):
        image = BytesIO()
        with Image.new('RGB', (width, 8)) as canvas:
            canvas.save(image, 'JPEG')
        with pytest.raises(GameAssetError):
            layout(image.getvalue())
        if width == 3840:
            assert layout(image.getvalue(), marco=True)[0].width == width
        else:
            with pytest.raises(GameAssetError):
                layout(image.getvalue(), marco=True)
    assert not loc.opaque_movie('plain-marco-others-v1', 'fake.wmv', b'fake')
    assert not loc.opaque_movie('plain-marco-data-v1', 'fake.wmv', b'fake')


def test_marco_jpeg_rejects_tiles_and_preserves_markers():
    from PIL import Image
    from plugins.vn_kirikiri.seven_days_jpeg import SevenDaysJpeg, MARCO_CONFIG, layout
    from scriptneko.sdk import encode_rgba_png
    codec = SevenDaysJpeg()
    def canvas(height):
        image = BytesIO()
        with Image.new('RGB', (8, height), 'white') as raster:
            raster.save(image, 'JPEG')
        return image.getvalue()
    with pytest.raises(GameAssetError):
        codec.decode(canvas(12000), MARCO_CONFIG)
    sample = canvas(2200)
    tag = b'\xff\xe3\0\x06DEMO'
    raw = sample[:2] + tag + sample[2:]
    with pytest.raises(GameAssetError):
        codec.decode(sample[:2] + tag * 131073 + sample[2:], MARCO_CONFIG)
    doc = codec.decode(raw, MARCO_CONFIG)
    assert codec.encode(doc, {}, MARCO_CONFIG) == raw
    new = encode_rgba_png(8, 2200, bytes((0, 0, 0, 255)) * (8 * 2200))
    changed = codec.encode(doc, {doc.frames[0].frame_id: new}, MARCO_CONFIG)
    assert changed != raw and layout(changed, marco=True) == layout(raw, marco=True)
    assert codec.decode(changed, MARCO_CONFIG).frames[0].png == new
