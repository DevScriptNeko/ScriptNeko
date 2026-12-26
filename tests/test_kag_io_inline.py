# SPDX-License-Identifier: GPL-3.0-only
"""io inline KAG attributes on ordinary text, not on executable fields."""
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import kag_io_inline as inline
from plugins.vn_kirikiri import kag_unicode as codec
from plugins.vn_kirikiri.scenario import KagScenario
from scriptneko.sdk import FormatError
from scriptneko.vn_auto import kiri_kag


_PLAIN = {'variant': codec.VARIANT, 'dialect': 'plain'}
_HINTS = ('Intro\r\n[link hint="Open page" exp="variable=1"]Link[endlink]\\\r\n'
          '[link hint="Open page" exp="variable=2"]Next[endlink]\\\r\n')
_RUBY = (';[ruby text="comment"]X\r\nRead[ruby text="a"]X[ruby text="b"]Y now[l]\\\r\n'
         '[iscript]\r\nvar x = 1;\r\n[endscript]\r\n')
_CASES = {
    'io-ja-about': (_HINTS, (('line-2-span-1', 'hint-2'), ('line-3-span-1', 'hint-3'))),
    'io-en-about': (_HINTS, (('line-2-span-1', 'hint-2'), ('line-3-span-1', 'hint-3'))),
    'io-ja-eve': (_RUBY, (('line-2-span-1', 'ruby-2-0'), ('line-2-span-2', 'ruby-2-1'))),
}


@pytest.fixture(params=tuple(_CASES))
def reviewed(monkeypatch, request):
    dialect = request.param
    sample, fields = _CASES[dialect]
    raw = sample.encode('cp932')
    plain = KagScenario().parse(raw, {'variant': 'kag-text-v1', 'encoding': 'cp932'})
    digest, _, _ = inline._project(plain, fields)
    monkeypatch.setitem(inline._LAYOUTS, dialect, (digest, fields))
    return raw, dict(_PLAIN, dialect=dialect)


def test_two_rounds_preserve_controls_and_ordinary_spans(reviewed):
    raw, config = reviewed
    original = codec.parse(raw, config)
    legacy = codec.parse(raw, _PLAIN)
    rows = (u for u in original.units if u.key.startswith('line-'))
    assert tuple(replace(u, order=i) for i, u in enumerate(rows)) == legacy.units
    assert codec.render(original, {}, config) == raw
    assert all(u.speaker is None for u in original.units)
    assert [u.order for u in original.units] == list(range(5))
    assert [u.source for u in original.units] == (
        ['Read', 'a', 'X', 'b', 'Y now'] if config['dialect'] == 'io-ja-eve'
        else ['Intro', 'Open page', 'Link', 'Open page', 'Next'])
    first = {u.key: f'Item{i}' for i, u in enumerate(original.units)}
    out = codec.render(original, first, config)
    assert out == codec.render(original, dict(reversed(list(first.items()))), config)
    assert not out.startswith(b'\xff\xfe')
    fresh = codec.parse(out, config)
    assert fresh.units == tuple(replace(u, source=first[u.key]) for u in original.units)
    second = {fresh.units[1].key: 'Gęś', fresh.units[2].key: 'Nowe [słowo]'}
    wide = codec.render(fresh, second, config)
    assert wide.startswith(b'\xff\xfe')
    reread = codec.parse(wide, config)
    assert reread.units == tuple(replace(u, source=second.get(u.key, u.source)) for u in fresh.units)
    assert codec.render(reread, {u.key: u.source for u in reread.units}, config) == wide
    text = wide[2:].decode('utf-16-le')
    if config['dialect'] == 'io-ja-eve':
        assert text.startswith(';[ruby text="comment"]X\r\n')
        assert '[iscript]\r\nvar x = 1;\r\n[endscript]' in text
    else:
        assert 'exp="variable=1"' in text and 'exp="variable=2"' in text


@pytest.mark.parametrize('bad', [
    '', ' spaces', 'x\nY', 'a" exp="x', '[link]', '&variable', '%x', 'abc' * 43, 'x\\y',
])
def test_prevent_attribute_injection(reviewed, bad):
    raw, config = reviewed
    doc = codec.parse(raw, config)
    with pytest.raises(FormatError):
        codec.render(doc, {doc.units[1].key: bad}, config)


def test_reject_control_edits_or_different_document(reviewed):
    raw, config = reviewed
    doc = codec.parse(raw, config)
    with pytest.raises(FormatError):
        codec.parse(raw.replace(b'1', b'3'), config)
    with pytest.raises(FormatError):
        codec.parse(raw.replace(b'hint=', b'name=').replace(b'ruby ', b'link '), config)
    with pytest.raises(FormatError):
        codec.render(replace(doc, units=doc.units[1:]), {}, config)
    with pytest.raises(FormatError):
        codec.render(doc, {'line-1-span-99': 'new'}, config)
    with pytest.raises(FormatError):
        codec.parse(raw, dict(config, variant=codec.AUTO))


def test_scanner_probe_leaves_attributes_alone(reviewed):
    from scriptneko.vn_auto.probes import probe
    from tests.test_vn_auto_catalogue import providers

    raw, config = reviewed
    before = codec.parse(raw, config)
    assets, formats = providers(('vn_kirikiri',))
    binding = kiri_kag.Binding('dialogue', 'vn_kirikiri:kag', config)
    edited = probe(binding, raw, assets, formats, before.units[0].source)
    edited.verify(edited.modified)
    after = codec.parse(edited.modified, config)
    assert after.units[:2] == before.units[:2]
    assert after.units[2].source == before.units[0].source
    assert after.units[3:] == before.units[3:]


def test_binding_checks_content_and_edition(reviewed, monkeypatch):
    raw, config = reviewed
    locale = config['dialect'].split('-')[1]
    ed = next(ed for ed in kiri_kag._ARCHIVES if ed.pair == 'io' and ed.locale == locale)
    mapped = kiri_kag._IO_INLINE[locale]
    name = next(k for k, (dialect, _) in mapped.items() if dialect == config['dialect'])
    assert kiri_kag.binding(ed, name, raw) is None
    monkeypatch.setitem(mapped, name, (config['dialect'], sha256(raw).hexdigest()))
    assert kiri_kag.binding(ed, name, raw).config == config
    assert kiri_kag.binding(ed, name, raw + b' ') is None
    assert kiri_kag.binding(replace(ed, digest='a' * 64), name, raw).config == _PLAIN
