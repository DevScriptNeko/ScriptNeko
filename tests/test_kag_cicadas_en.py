# SPDX-License-Identifier: GPL-3.0-only
"""Standalone synthetic XP3 EN patch fields, including positional replay."""
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import kag_attributes, kag_cicadas_en, kag_unicode, kag_wrap
from scriptneko.sdk import FormatError
from scriptneko.vn_auto import kiri_kag

_CFG = {'variant': kag_unicode.VARIANT, 'dialect': 'cicadas-en'}
_WRAP = {'variant': kag_unicode.VARIANT, 'dialect': 'wrap'}
_TEXT = ('[ps s=sample n=Ada][wrap text="Hello"]Hello [exruby ruby=aa,bb text=Sun,set]'
         '[wrap text="!"]![pe]\r\n[ps s=sample m=true][wrap text="Wait"]Wait[pe]\r\n'
         '[endtitle text="End"]\r\n[eval exp="v=1"]\r\n')
_RAW = _TEXT.encode('cp932')


@pytest.fixture
def pinned(monkeypatch):
    body = kag_wrap.parse(_RAW, kag_wrap.config())
    gaps = [(l, r, u.key) for (l, r), u in zip(body.state.spans, body.units, strict=True)]
    for key, text in (('exruby-1-0-text', 'Sun,set'), ('exruby-1-0-ruby', 'aa,bb'),
                      ('endtitle-3', 'End')):
        start = _TEXT.index(text)
        gaps.append((start, start + len(text), key))
    monkeypatch.setattr(kag_cicadas_en, '_LAYOUT', kag_attributes._layout(_TEXT, gaps))
    return kag_unicode.parse(_RAW, _CFG)


def test_paired_ruby_slots_and_original_roles_survive_two_edits(pinned):
    assert [u.source for u in pinned.units] == ['Hello', 'Sun,set', 'aa,bb', '!', 'Wait', 'End']
    assert [u.speaker for u in pinned.units] == ['Ada'] * 4 + [None, None]
    assert kag_unicode.render(pinned, {}, _CFG) == _RAW
    old = kag_unicode.parse(_RAW, _WRAP)
    assert [u.source for u in old.units] == ['Hello', '!', 'Wait']
    edits = {'wrap-1-0': 'A longer string', 'exruby-1-0-text': 'Sea,side',
             'exruby-1-0-ruby': 'xx,yy', 'endtitle-3': 'A new ending'}
    encoded = kag_unicode.render(pinned, edits, _CFG)
    assert not encoded.startswith(b'\xff\xfe')
    fresh = kag_unicode.parse(encoded, _CFG)
    assert fresh.units == tuple(replace(u, source=edits.get(u.key, u.source)) for u in pinned.units)
    second = {'exruby-1-0-ruby': 'łó,dź', 'wrap-1-0': 'Łąka', 'endtitle-3': 'Północ'}
    wide = kag_unicode.render(fresh, second, _CFG)
    assert wide.startswith(b'\xff\xfe')
    assert wide[2:].decode('utf-16-le').endswith('[eval exp="v=1"]\r\n')
    after = kag_unicode.parse(wide, _CFG)
    assert after.units == tuple(replace(u, source=second.get(u.key, u.source)) for u in fresh.units)
    assert kag_unicode.render(after, {u.key: u.source for u in after.units}, _CFG) == wide


@pytest.mark.parametrize('before,after', [
    ('Ada', 'Ela'), ('s=sample', 's=else'), ('v=1', 'v=2'), ('exruby', 'ruby'),
    ('aa,bb', 'aa'), ('[pe]', '[p]'), ('[endtitle', '[title'), ('Sun,set', '&x,x'),
])
def test_control_and_role_changes_rejected(pinned, before, after):
    with pytest.raises(FormatError):
        kag_unicode.parse(_RAW.replace(before.encode(), after.encode()), _CFG)


@pytest.mark.parametrize('key,invalid', [
    ('exruby-1-0-text', 'one'), ('exruby-1-0-ruby', 'a,'), ('exruby-1-0-text', 'a b,c'),
    ('exruby-1-0-ruby', 'a;&x,b'), ('endtitle-3', '%title'), ('endtitle-3', '&value'),
    ('endtitle-3', '$' + '{var}'), ('endtitle-3', '[r]'), ('endtitle-3', 'ok\nbad'),
    ('endtitle-3', '"'), ('endtitle-3', ''), ('endtitle-3', 'a' * 129), ('ps-1', 'Renamed'),
])
def test_no_control_insertion_or_unmatched_segment(pinned, key, invalid):
    with pytest.raises(FormatError):
        kag_unicode.render(pinned, {key: invalid}, _CFG)


def test_binding_requires_reviewed_archive_member_and_content(monkeypatch):
    ed = next(ed for ed in kiri_kag._ARCHIVES if ed.digest == kiri_kag._CICADAS_EN)
    assert kiri_kag.binding(ed, 'scenario.ks', _RAW) is None
    content = _RAW.ljust(77765)
    assert kiri_kag.binding(ed, 'scenario.ks', content) is None
    monkeypatch.setattr(kiri_kag, '_CICADAS_MAIN', sha256(content).hexdigest())
    assert kiri_kag.binding(ed, 'scenario.ks', content).config == _CFG
    with pytest.raises(FormatError):
        kag_unicode.parse(_RAW, dict(_CFG, variant=kag_unicode.AUTO))


def test_probe_skips_all_segmented_fields(pinned):
    from scriptneko.vn_auto.probes import probe
    from tests.test_vn_auto_catalogue import providers

    assets, formats = providers(('vn_kirikiri',))
    binding = kiri_kag.Binding('dialogue', 'vn_kirikiri:kag', _CFG)
    # The first field already matches the probe. The next one has a
    # segmented ruby reading and cannot safely be changed on its own.
    attempt = probe(binding, _RAW, assets, formats, 'Hello')
    attempt.verify(attempt.modified)
    after = kag_unicode.parse(attempt.modified, _CFG)
    assert after.units[:3] == pinned.units[:3]
    assert after.units[3].source == 'Hello'
    assert after.units[4:] == pinned.units[4:]
