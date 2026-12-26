# SPDX-License-Identifier: GPL-3.0-only
"""In-memory SCN and four-channel TLG fixtures with no game bytes."""
from dataclasses import replace
from struct import pack
import pytest

from plugins.vn_kirikiri import locale_xp3 as loc, nora, nora_tlg, tlg5
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png
from scriptneko.vn_auto import kiri_locales, kirikiri
from scriptneko.vn_auto.scan import scan, validate_plan
import test_marco_xp3 as first
from test_iro_tlg import flat
from test_nora_plain import _scenario
from test_vn_auto_catalogue import providers


def test_large_pimg_slot_exception_does_not_change_loose_images():
    assert tlg5.pimg_shape(2090, 2127)
    assert not tlg5.pimg_shape(2091, 2127)
    assert not tlg5.pimg_shape(2090, 2128)
    assert not tlg5.pimg_shape(2127, 2090)
    header = tlg5.RAW + b'\x04' + pack('<III', 2090, 2127, 4) + bytes(8)
    with pytest.raises(GameAssetError) as err:
        tlg5.decode(header)
    assert err.value.code == 'limit'
    with pytest.raises(GameAssetError) as err:
        tlg5.decode(header, pimg=True)
    assert err.value.code == 'bounds'


def sample(link=b'', x=b'0|0', mode=b'-1|-1'):
    body = flat()[44:]
    fields = (link, x, b'0|0', mode)
    tags = b''.join(b'1:%d=%d:' % (i, len(v)) + v + b',' for i, v in enumerate(fields, 1))
    return tlg5.WRAPPED + pack('<I', len(body)) + body + b'tags' + pack('<I', len(tags)) + tags


@pytest.mark.parametrize('linked', [True, False])
def test_local_layers_keep_links_and_position(linked):
    raw = sample(b'X000_0AA0AA_000A_A.tlg', b'10|-52', b'4|0') if linked else sample()
    slot = next(s for s in loc.SLOTS if s.variant == 'plain-nora-fgimage-v1')
    binding = kirikiri.binding(slot.path, 'a.tlg', raw, frozenset(), slot=slot)
    assert binding.config == {'variant': nora_tlg.VARIANT}
    assert kirikiri.binding(slot.path, 'a.tlg', raw, frozenset()) is None
    codec = tlg5.Tlg5Rgba()
    doc = codec.decode(raw, binding.config)
    assert codec.encode(doc, {}, binding.config) == raw
    assert codec.encode(doc, {'image': doc.frames[0].png}, binding.config) == raw
    rgba = bytes(range(8))
    edited = codec.encode(doc, {'image': encode_rgba_png(2, 1, rgba)}, binding.config)
    assert edited != raw and nora_tlg._parts(raw)[1] == nora_tlg._parts(edited)[1]
    nora_tlg.verify_edit(raw, edited)
    fresh = tlg5.Tlg5Rgba().decode(edited, binding.config)
    assert decode_png_rgba(fresh.frames[0].png) == (2, 1, rgba)
    with pytest.raises(GameAssetError):
        codec.encode(doc, {'image': encode_rgba_png(1, 2, rgba)}, binding.config)
    with pytest.raises(GameAssetError):
        tlg5.Tlg5OpaqueAdditive().decode(raw, binding.config)
    with pytest.raises(GameAssetError):
        nora_tlg.verify_edit(raw, sample(x=b'42|0'))


@pytest.mark.parametrize('raw', [
    flat()[44:], sample()[:-1], sample() + b'\0', sample(mode=b'4|0'),
    sample(x=b'01|0'), sample(b'../example.tlg', mode=b'4|0'),
    sample().replace(b'1:2=', b'1:1='), sample().replace(b'1:4=5:', b'1:4=9:'),
    sample().replace(b'TLG6', b'TLG5'),
])
def test_unknown_layout_is_not_accepted(raw):
    with pytest.raises(GameAssetError):
        nora_tlg.decode(raw)


@pytest.mark.parametrize('locale', ['ja', 'en', 'zh-CN', 'zh-TW'])
def test_scn_editions_are_distinct(monkeypatch, tmp_path, locale):
    monkeypatch.setattr(first, '_scenario', _scenario)
    raw, template, scn = first.archive(monkeypatch)
    slot = replace(template, title='nora', locale='data', path='data.xp3')
    monkeypatch.setattr(loc, 'SLOTS', (slot,))
    monkeypatch.setattr(loc, 'VARIANTS', {slot.variant: slot})
    monkeypatch.setattr(kiri_locales, '_NORA', {slot.path: slot.digest})
    (tmp_path / slot.path).write_bytes(raw)
    (tmp_path / 'voice.xp3').write_bytes(b'untouched')
    r = scan(tmp_path, providers, source_locale=locale, target_locale='pl')
    assert r.profile and validate_plan(r.profile) == ('vn_kirikiri',)
    assert r.profile.source_locales == (locale,)
    assert r.evidence[0]['noop_sha256'] == slot.digest != r.evidence[0]['edited_sha256']
    assert r.lines == len(nora.parse(scn, nora.config(locale)).units) and r.images == 1
    assert r.speaker_lines
    with pytest.raises(GameAssetError):
        validate_plan(replace(r.profile, sources=(replace(r.profile.sources[0], sha256='0'*64),)))
    assert not scan(tmp_path, providers, source_locale='fr', target_locale='pl').profile
    (tmp_path / 'patch.xp3').write_bytes(raw)
    assert not scan(tmp_path, providers, source_locale=locale, target_locale='pl').profile
