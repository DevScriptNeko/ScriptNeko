"""Synthetic UTF-16LE samples with repeated typographic indentation."""
from codecs import BOM_UTF16_LE
from dataclasses import replace
import pytest

from plugins.vn_kirikiri import kag_wrap
from scriptneko.sdk import FormatError


def _pair(word):
    return '[wrap text="' + word.replace('"', '-') + '"]' + word


def _encode(text):
    return BOM_UTF16_LE + text.encode('utf-16-le')


def test_mirrored_indent_is_layout_and_survives_rewording():
    cfg = kag_wrap.config('utf-16-le')
    src = _pair('　A') + ' ' + _pair('test') + '[r]\\\r\n' + _pair('More')
    doc = kag_wrap.parse(_encode(src), cfg)
    assert [u.source for u in doc.units] == ['A test', 'More']
    assert doc.state.indents == (True, False)
    assert kag_wrap.render(doc, {u.key: u.source for u in doc.units}, cfg) == _encode(src)
    edit = 'Łódź "İstanbul"'
    output = kag_wrap.render(doc, {doc.units[0].key: edit}, cfg)
    expected = _pair('　Łódź') + ' ' + _pair('"İstanbul"') + '[r]\\\r\n' + _pair('More')
    assert output == _encode(expected)
    fresh = kag_wrap.parse(output, cfg)
    assert fresh.units == (replace(doc.units[0], source=edit), doc.units[1])
    assert fresh.state.indents == doc.state.indents


@pytest.mark.parametrize('separator', [' ', '[r]', '[font color=0xABC123]'])
def test_new_indented_span_starts_a_separate_unit(separator):
    cfg = kag_wrap.config('utf-16-le')
    src = _pair('First') + separator + _pair('　Second')
    doc = kag_wrap.parse(_encode(src), cfg)
    assert [u.source for u in doc.units] == ['First', 'Second']
    assert doc.state.indents == (False, True)
    assert kag_wrap.render(doc, {doc.units[1].key: 'Now'}, cfg) == _encode(src.replace('Second', 'Now'))


@pytest.mark.parametrize('bad', [
    _pair('　　word'), _pair('　%command'), _pair('　&name'), _pair('　@jump'),
    '[wrap text="　A"]A', '[wrap text="A"]　A', _pair(' A'),
])
def test_indent_does_not_hide_unpaired_or_active_words(bad):
    with pytest.raises(FormatError):
        kag_wrap.parse(_encode(bad), kag_wrap.config('utf-16-le'))


def test_cp932_does_not_acquire_an_implicit_indent():
    with pytest.raises(FormatError):
        kag_wrap.parse(_pair('　A').encode('cp932'), kag_wrap.config())


def test_indentation_is_not_editable_and_counts_against_word_limit():
    cfg = kag_wrap.config('utf-16-le')
    doc = kag_wrap.parse(_encode(_pair('　A')), cfg)
    for target in ('　pad', 'x' * 512, 'x 　y'):
        with pytest.raises(FormatError):
            kag_wrap.render(doc, {doc.units[0].key: target}, cfg)
    with pytest.raises(FormatError):
        kag_wrap.render(replace(doc, state=replace(doc.state, indents=(False,))),
                        {doc.units[0].key: 'B'}, cfg)
