# SPDX-License-Identifier: GPL-3.0-only
"""Handwritten KAG wrap examples. No game files or downloaded code."""
from dataclasses import replace

import pytest

from plugins.vn_kirikiri import kag_wrap
from plugins.vn_kirikiri.scenario import KagScenario
from scriptneko.sdk import FormatError


def _pair(item):
    return '[wrap text="' + item.replace('"', '-') + '"]' + item


def _body():
    name = '[name]' + _pair('Mira') + '[r]' + _pair('Smith') + '[dia]'
    return (';ignored\r\n*start\r\n' + name + '[k]' + _pair('This') + ' ' + _pair('"works"') +
            '[font color=0xABC123]' + _pair('well.') + '[r][me]\r\n' +
            _pair('Next') + ' ' + _pair('line') + '[r]\r\n')


def _raw(text, encoding='cp932'):
    return (b'\xff\xfe' if encoding == 'utf-16-le' else b'') + text.encode(encoding)


@pytest.mark.parametrize('encoding', ['cp932', 'utf-16-le'])
def test_names_and_redundant_text_attributes(encoding):
    codec = KagScenario()
    cfg = kag_wrap.config(encoding)
    assert kag_wrap.validate_config(cfg) is None
    assert codec.validate_config(cfg) is None
    raw = _raw(_body(), encoding)
    assert kag_wrap.candidate('test.KS', raw)
    assert not kag_wrap.candidate('test.ks.bak', raw)
    doc = codec.parse(raw, cfg)
    assert [(u.source, u.speaker) for u in doc.units] == [
        ('This "works"', 'Mira Smith'), ('well.', 'Mira Smith'), ('Next line', None)]
    assert codec.render(doc, {u.key: u.source for u in doc.units}, cfg) == raw
    assert codec.render(doc, {}, cfg) == raw
    target = '"Very"  good' if encoding == 'cp932' else '"Łódź"  ışık'
    updates = {doc.units[0].key: target, doc.units[2].key: '続き'}
    changed = codec.render(doc, updates, cfg)
    a, b = target.split('  ')
    expected = _body().replace(_pair('This') + ' ' + _pair('"works"'), _pair(a) + '  ' + _pair(b))
    expected = expected.replace(_pair('Next') + ' ' + _pair('line'), _pair('続き'))
    assert changed == _raw(expected, encoding)
    fresh = KagScenario().parse(changed, cfg)
    assert fresh.units == tuple(replace(u, source=updates.get(u.key, u.source)) for u in doc.units)


def test_opaque_escape_space_and_bracket_tokens_stay_in_place():
    locked = _pair('\\') + '[r]' + '[wrap text=""]    ' + _pair('　　') + '[r]' + _pair('old') + ' [[tail]'
    raw = _raw(_pair('before') + locked + _pair('after'))
    cfg = kag_wrap.config()
    doc = kag_wrap.parse(raw, cfg)
    assert [u.source for u in doc.units] == ['before', 'after']
    assert kag_wrap.render(doc, {doc.units[0].key: 'new'}, cfg) == _raw(_pair('new') + locked + _pair('after'))


def test_unrelated_data_is_never_translated():
    code = ';comment\r\n@iscript\r\nvar a = 1;\r\n@endscript\r\n*label\r\n'
    src = _raw(code + 'outside[font color=0x000000]' + _pair('visible') + '[r]suffix')
    cfg = kag_wrap.config()
    doc = kag_wrap.parse(src, cfg)
    assert [u.source for u in doc.units] == ['visible']
    assert kag_wrap.render(doc, {doc.units[0].key: 'ok'}, cfg) == src.replace(b'visible', b'ok')


@pytest.mark.parametrize('bad', [
    _body().replace('[dia]', ''), _body().replace('[name]', ''),
    _body().replace('[k]', '[jump]'), _body().replace('[me]', '[r]'),
    _body().replace('[font color=0xABC123]', '[font color=&flag]'),
    _body().replace('[name]', '[name n=Alice]'), _body().replace('Mira', 'Other', 1),
    _body().replace('Smith', '&name'), _body().replace('Smith', ' '),
    _body().replace('[wrap text="This"]', '[wrap text="Other"]'),
    _body().replace('[wrap text="This"]', '[wrap text="This" other=1]'),
    _body().replace('[wrap text="This"]', '[wrap text=&a]'),
    _pair('&flag'), _pair('%var'), _pair('\\x'), _pair(' a'), _pair('x@jump'), _pair('x[user]'),
    '[ignore]' + _pair('secret') + '[endignore]', '[macro name=x]' + _pair('x') + '[endmacro]',
    '@iscript\r\n' + _pair('foo') + '\r\n@endscript', ';' + _pair('text'),
    '*' + _pair('text'), '@x ' + _pair('text'), '[wrap text=""]  ', _pair('\\'),
])
def test_unqualified_controls_are_never_exposed(bad):
    assert not kag_wrap.candidate('demo.ks', _raw(bad))
    with pytest.raises(FormatError):
        kag_wrap.parse(_raw(bad), kag_wrap.config())


@pytest.mark.parametrize('value', [
    None, 1, '', '  ', ' lead', 'end ', 'x\n@y', 'x\r', 'x\t', 'x\0', '\u2028', '\ufeff',
    '[tag]', ']', '\\', '%v', '&f', 'hello %arg', '@eval', 'x' * 513, 'a ' * 2049, 'łódź', 'İğne',
])
def test_edits_must_be_literals_in_the_pinned_encoding(value):
    cfg = kag_wrap.config()
    doc = kag_wrap.parse(_raw(_body()), cfg)
    with pytest.raises(FormatError):
        kag_wrap.render(doc, {doc.units[0].key: value}, cfg)


@pytest.mark.parametrize('cfg', [None, {}, {'variant': kag_wrap.VARIANT}, {'encoding': 'cp932'},
                                 {'variant': kag_wrap.VARIANT, 'encoding': 'utf-8'},
                                 dict(kag_wrap.config(), unexpected='x')])
def test_reject_invalid_settings(cfg):
    with pytest.raises(FormatError):
        kag_wrap.validate_config(cfg)


def test_unknown_key_forged_snapshot_and_pinned_bom():
    cfg = kag_wrap.config()
    doc = kag_wrap.parse(_raw(_body()), cfg)
    with pytest.raises(FormatError):
        kag_wrap.render(doc, {'bad-key': 'text'}, cfg)
    with pytest.raises(FormatError):
        kag_wrap.render(replace(doc, state=None), {}, cfg)
    with pytest.raises(FormatError):
        kag_wrap.render(replace(doc, units=doc.units[1:]), {}, cfg)
    with pytest.raises(FormatError):
        kag_wrap.parse(_body().encode('utf-16-le'), kag_wrap.config('utf-16-le'))
    with pytest.raises(FormatError):
        kag_wrap.parse(_raw(_body(), 'utf-16-le'), cfg)
    with pytest.raises(FormatError):
        kag_wrap.parse(_raw(_body()), kag_wrap.config('utf-16-le'))


def test_snapshot_must_stay_intact_through_translation_callbacks():
    cfg = kag_wrap.config()
    doc = kag_wrap.parse(_raw(_body()), cfg)

    class Changes(dict):
        def __getitem__(self, key):
            object.__setattr__(doc, 'units', ())
            return super().__getitem__(key)

    with pytest.raises(FormatError):
        kag_wrap.render(doc, Changes({doc.units[0].key: 'text'}), cfg)
