# SPDX-License-Identifier: GPL-3.0-only
"""Handwritten minimal layouts. No game script or media."""
from codecs import BOM_UTF16_LE
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import kag_wrap as wrap
from scriptneko.sdk import FormatError


def _bytes(text, encoding):
    return (BOM_UTF16_LE if encoding == 'utf-16-le' else b'') + text.encode(encoding)


def _pair(text):
    return '[wrap text="' + text + '"]' + text


def _digest(text):
    return sha256(text.encode()).hexdigest()


@pytest.mark.parametrize('encoding', ['cp932', 'utf-16-le'])
def test_names_are_read_only_and_link_the_immediate_line(monkeypatch, encoding):
    name = _pair('Ari') + '[r]'
    unknown = _pair('???') + '[r]'
    template = '@layerkesu0\r\n{}\r\n{}[p]\r\n{}[p]\r\n{}\r\n{}[p]'
    body = template.format(name, _pair('Hello'), _pair('Next'), unknown, _pair('World'))
    cfg = wrap.config(encoding)
    raw = _bytes(body, encoding)
    ordinary = wrap.parse(raw, cfg)
    assert len(ordinary.units) == 5
    assert all(u.speaker is None for u in ordinary.units)
    shape = template.format('\0[r]', '\0', '\0', '\0[r]', '\0')
    monkeypatch.setattr(wrap, '_HAZE', _digest(shape))
    monkeypatch.setattr(wrap, '_HAZE_LABELS', _digest(name + '\n' + unknown))
    doc = wrap.parse(raw, cfg)
    assert [(u.order, u.source, u.speaker) for u in doc.units] == [
        (0, 'Hello', 'Ari'), (1, 'Next', None), (2, 'World', None)]
    assert wrap.render(doc, {}, cfg) == raw
    with pytest.raises(FormatError):
        wrap.render(doc, {ordinary.units[0].key: 'Bri'}, cfg)
    with pytest.raises(FormatError):
        wrap.parse(_bytes(body.replace('Ari', 'Bri'), encoding), cfg)
    changed = wrap.render(doc, {doc.units[0].key: 'Two words'}, cfg)
    assert name.encode(encoding) in changed
    fresh = wrap.parse(changed, cfg)
    assert [(u.source, u.speaker) for u in fresh.units] == [
        ('Two words', 'Ari'), ('Next', None), ('World', None)]


@pytest.mark.parametrize('encoding', ['cp932', 'utf-16-le'])
def test_paired_cm_labels_bind_once_and_keep_trailing_space(monkeypatch, encoding):
    label = '[cm]' + _pair('Guide') + ' '
    body = label + '\r\n' + _pair('Hello') + '[r]' + _pair('Then') + '[p]\r\n' + _pair('Next')
    shape = '[cm]\0 \r\n\0[r]\0[p]\r\n\0'
    cfg = wrap.config(encoding)
    raw = _bytes(body, encoding)
    assert all(u.speaker is None for u in wrap.parse(raw, cfg).units)
    monkeypatch.setattr(wrap, '_SOREMATA', _digest(shape))
    monkeypatch.setattr(wrap, '_SOREMATA_NAMES', _digest(label))
    doc = wrap.parse(raw, cfg)
    assert [u.source for u in doc.units] == ['Hello', 'Then', 'Next']
    assert [u.speaker for u in doc.units] == ['Guide', 'Guide', None]
    with pytest.raises(FormatError):
        wrap.parse(_bytes(body.replace('Guide', 'Other'), encoding), cfg)
    assert wrap.render(doc, {}, cfg) == raw
    result = wrap.render(doc, {u.key: 'New words' for u in doc.units}, cfg)
    assert label.encode(encoding) in result
    assert [u.speaker for u in wrap.parse(result, cfg).units] == ['Guide', 'Guide', None]


@pytest.mark.parametrize('encoding', ['cp932', 'utf-16-le'])
def test_named_ps_binds_both_runs_and_never_uses_storage(monkeypatch, encoding):
    template = ('[ps s=sample n=Ari  ]{}[r]{}[pe]\r\n'
                '[ps storage=asset name=Girl]{}[pe]\r\n'
                '[ps s=sample m=true]{}[pe]\r\n'
                '[ps]{}[pe]\r\n'
                '[ps s=sample n=Bob]{}\r\n'
                '[ps s=sample n=Cora]{}[pe][ps]{}[pe]\r\n'
                '[ps s=sample n=Eve n=Ann]{}[pe]')
    cfg = wrap.config(encoding)
    body = template.format(*[_pair(str(i)) for i in range(9)])
    raw = _bytes(body, encoding)
    assert all(u.speaker is None for u in wrap.parse(raw, cfg).units)
    monkeypatch.setattr(wrap, '_CICADAS', {_digest(template.format(*['\0'] * 9))})
    doc = wrap.parse(raw, cfg)
    names = ['Ari', 'Ari', 'Girl'] + [None] * 6
    assert [u.speaker for u in doc.units] == names
    assert wrap.render(doc, {}, cfg) == raw
    changed = wrap.render(doc, {u.key: 'New text' for u in doc.units}, cfg)
    assert [u.speaker for u in wrap.parse(changed, cfg).units] == names
    reordered = _bytes(body.replace('n=Ari', 'n=Eve'), encoding)
    assert all(u.speaker is None for u in wrap.parse(reordered, cfg).units)
