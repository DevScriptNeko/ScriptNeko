# SPDX-License-Identifier: GPL-3.0-only
"""Pure TJS literal round trips and label readback in Kunado dictionaries."""
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import kunado_language_picker as picker
from plugins.vn_kirikiri.kunado_chinese_text import ChineseDisplayTable, ChineseStory, chinese_names
from plugins.vn_kirikiri.kunado_display_markers import DisplayMarkerDictionary
from plugins.vn_kirikiri.kunado_display_tables import DisplayTable
from plugins.vn_kirikiri.kunado_named_display import display_values
from scriptneko.sdk import FormatError


def _story(codec):
    raw = b'tf.nowMessageLang="sn"; tf.langScenario=%["1"=>"One", "2"=>"Two\\nThree"];'
    cfg = {'variant': codec.variant}
    doc = codec.parse(raw, cfg)
    assert len(doc.units) == 2 and codec.render(doc, {}, cfg) == raw
    return doc, cfg


def _table(codec, table):
    raw = (f'@iscript\ntf.{table} = %["id"=>"One", "pair"=>"Two & Three"];\n'
           '@endscript\n@return').encode()
    cfg = {'table': table}
    doc = codec.parse(raw, cfg)
    assert len(doc.units) == 2 and codec.render(doc, {}, cfg) == raw
    return doc, cfg


SAMPLES = ('„Koń”', '「雨。」', 'بخير، نعم؟', 'वन।')


@pytest.mark.parametrize('codec', [DisplayMarkerDictionary(), ChineseStory()])
@pytest.mark.parametrize('target', SAMPLES)
def test_local_punctuation_preserves_controls(codec, target):
    doc, cfg = _story(codec)
    edited = codec.render(doc, {doc.units[1].key: target + '\nTwo'}, cfg)
    assert edited == doc.raw.replace(b'Two\\nThree', target.encode() + b'\\nTwo')
    assert [u.source for u in codec.parse(edited, cfg).units] == ['One', target + '\nTwo']


@pytest.mark.parametrize('codec,read', [(DisplayTable(), display_values), (ChineseDisplayTable(), chinese_names)])
@pytest.mark.parametrize('target', [*SAMPLES, 'X'*128])
def test_name_bounds_match_fresh_speaker_projection(codec, read, target):
    doc, cfg = _table(codec, '_nameLang')
    edited = codec.render(doc, {'id': target}, cfg)
    assert read(edited) == {'id': target, 'pair': 'Two & Three'}
    assert codec.parse(edited, cfg).units[0].source == target
    assert codec.render(doc, {'id': 'One'}, cfg) == doc.raw
    for invalid in ('X'*129, 'A\u3000B', 'X\nY', 'a;b\nc', 'X\uff65Y', 'X\u202eY', 'A\u200bB'):
        with pytest.raises(FormatError):
            codec.render(doc, {'id': invalid}, cfg)
    with pytest.raises(FormatError):
        codec.render(doc, {'pair': 'Two Three'}, cfg)
    ui, cfg = _table(codec, '_systemLang')
    long_text = target + 'X'*128
    assert codec.parse(codec.render(ui, {'id': long_text}, cfg), cfg).units[0].source == long_text


@pytest.mark.parametrize('bad', ['x"', 'x\\n', 'x\n', 'x&z', 'x/y', 'x%y', 'x\u202e', 'x＠', 'x［', 'x／', 'x\u2028'])
def test_local_punctuation_does_not_authorize_delimiters_or_controls(bad):
    for codec in DisplayMarkerDictionary(), ChineseStory():
        doc, cfg = _story(codec)
        with pytest.raises(FormatError):
            codec.render(doc, {doc.units[0].key: bad}, cfg)
    for codec in DisplayTable(), ChineseDisplayTable():
        ui, cfg = _table(codec, '_systemLang')
        with pytest.raises(FormatError):
            codec.render(ui, {'id': bad}, cfg)


@pytest.mark.parametrize('target', SAMPLES)
def test_picker_local_punctuation_still_requires_masked_template(monkeypatch, target):
    def make(empty):
        lines = ['; synthetic'] * 1444
        for key, _, positions in picker._FIELDS:
            for n in positions:
                label = '' if empty else ('OK' if key == 'picker-confirm' else key)
                lines[n - 1] = f'test_{n}("{label}");'
        return b'\xff\xfe' + ('\r\n'.join(lines)+'\r\n').encode('utf-16-le')

    monkeypatch.setattr(picker, '_MASKED', sha256(make(True)).hexdigest())
    codec = DisplayTable()
    cfg = {'table': picker.TABLE}
    doc = codec.parse(make(False), cfg)
    edited = codec.render(doc, {'picker-zh-TW': target}, cfg)
    assert codec.parse(edited, cfg).units[3].source == target
    assert edited.count(target.encode('utf-16-le')) == 2
    with pytest.raises(FormatError):
        codec.parse(edited.replace(b';\x00', b'!\x00', 1), cfg)
