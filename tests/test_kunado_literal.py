# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic example of the exact one-character TJS escape in sn1160."""
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import kunado_chinese_text as chinese
from plugins.vn_kirikiri.kunado_dictionary import StaticDictionary
from scriptneko.sdk import FormatError

EXAMPLE = '古' * 18 + '\\就' + '今' * 8
CONFIG = {'variant': chinese.ChineseStory.variant}


def _row(value=EXAMPLE, scene='sn1160', key='27305'):
    return (f'tf.nowMessageLang = "{scene}";\ntf.langScenario = %[\n'
            f'  "{key}" => "{value}",\n  "27306" => "OK",\n];\n').encode()


def test_no_general_extension_to_escape_rules():
    native = chinese.ChineseStory()
    assert [u.source for u in native.parse(_row(), CONFIG).units] == ['OK']
    assert native.project_value(EXAMPLE, True) is None
    other = StaticDictionary()
    assert [u.source for u in other.parse(_row(), {'variant': other.variant}).units] == ['OK']


@pytest.fixture
def reviewed(monkeypatch):
    monkeypatch.setattr(chinese, '_SN1160_VALUES', frozenset({sha256(EXAMPLE.encode()).hexdigest()}))
    return chinese.ChineseStory()


def test_canonical_text_left_untouched_until_translated(reviewed):
    raw = _row()
    document = reviewed.parse(raw, CONFIG)
    visible = EXAMPLE.replace('\\就', '就')
    assert [(u.key, u.source) for u in document.units] == [('pair-000000', visible), ('pair-000001', 'OK')]
    assert reviewed.render(document, {u.key: u.source for u in document.units}, CONFIG) == raw
    assert reviewed.render(document, {'pair-000001': 'Zapis'}, CONFIG) == raw.replace(b'"OK"', b'"Zapis"')
    edited = reviewed.render(document, {'pair-000000': 'Żółć 日本語'}, CONFIG)
    assert edited == _row('Żółć 日本語')
    assert [u.source for u in reviewed.parse(edited, CONFIG).units] == ['Żółć 日本語', 'OK']


@pytest.mark.parametrize('bad', [
    _row(scene='sn1161'), _row(key='27306b'), _row(EXAMPLE.replace('古', '田')),
    _row(EXAMPLE.replace('就', '京')), _row(EXAMPLE.replace('\\', '\\\\')),
    _row(EXAMPLE.replace('\\就', '\\x41')), _row(EXAMPLE.replace('\\就', '\\t')),
])
def test_unqualified_spellings_remain_opaque(reviewed, bad):
    doc = reviewed.parse(bad, CONFIG)
    assert [u.key for u in doc.units] == ['pair-000001']
    with pytest.raises(FormatError):
        reviewed.render(doc, {'pair-000000': 'Never'}, CONFIG)


@pytest.mark.parametrize('target', ['\\就', 'a\\n', 'x\\x41', 'x%y', 'x"', 'a\tb', 'a\nb', ' padded'])
def test_user_edits_cannot_insert_backslashes_or_controls(reviewed, target):
    doc = reviewed.parse(_row(), CONFIG)
    with pytest.raises(FormatError):
        reviewed.render(doc, {'pair-000000': target}, CONFIG)
