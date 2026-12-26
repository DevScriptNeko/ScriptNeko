# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace

import pytest

from plugins.vn_kirikiri import seven_days_native_story as native
from plugins.vn_kirikiri.seven_days import CONDITION
from scriptneko.sdk import FormatError
from scriptneko.vn_auto import kiri_stock, kirikiri


def _raw(text):
    return b'\xff\xfe' + text.encode('utf-16-le')


@pytest.fixture(params=['ja', 'en'])
def stock(request, monkeypatch):
    lang = request.param
    if lang == 'ja':
        old, codec = '！', native.SevenDaysJapaneseRubyContextExactAnchors()
        en, ja = ' [emb exp="x"]![c]', '\u3000[emb exp="x"]！[c]'
    else:
        old, codec = '...', native.SevenDaysVoicedGameplayLines()
        en, ja = ' ...[c][clearsg]', '\u3000……[c][clearsg]'
    guards = {0, 5, 10, 15, 20}
    entries = [('Morning[c]', '朝[c]'), (en, ja), ('Day[c]', '日[c]'),
               (en, ja), ('Night[c]', '夜[c]')]
    lines = [row + '\r\n' for pair in entries
             for row in (CONDITION, pair[0], '[else]', pair[1], '[endif]')]
    lines.append('*anchor*[c]\r\n')
    text = ''.join(lines)
    data = _raw(text)
    story = 'test'
    hashes = [native._read(data, text, lines, guards, story, 'display', branch)[1]
              for branch in ('en', 'ja')]
    monkeypatch.setitem(native._LAYOUTS, native._layout(lines, guards), (story, 'display', *hashes))
    indices = (8, 18) if lang == 'ja' else (6, 16)
    monkeypatch.setitem(native._MARKS, (lang, story), indices)
    return codec, lang, text, old, indices


def test_new_stock_mode_preserves_existing_keys_and_shifts_offsets(stock):
    codec, lang, text, old, indices = stock
    path = next(iter(kiri_stock._STORIES))
    data = _raw(text)
    picked = kirikiri.binding('data.xp3', path, data, frozenset(), stock='seven-' + lang)
    assert (picked.config, picked.codec_id) == (codec.marks_config, codec.format_id)
    previous = codec.parse(data, codec.native_config)
    original = codec.parse(data, picked.config)
    assert tuple(replace(u, order=i) for i, u in enumerate(original.units[::2])) == previous.units
    assert tuple((u.key, u.source, u.speaker) for u in original.units[1::2]) == tuple(
        (f'line-{i+1}-{lang}-mark', old, None) for i in indices)
    assert codec.render(previous, {}, codec.native_config) == data
    assert codec.render(original, {u.key: u.source for u in original.units}, picked.config) == data
    edits = dict(zip((u.key for u in original.units),
                     ('New day', '…', 'A', 'What?!', 'Later'), strict=True))
    output = codec.render(original, edits, picked.config)
    expected = text
    for u in original.units:
        expected = expected.replace(u.source, edits[u.key], 1)
    assert output == _raw(expected)
    fresh = type(codec)().parse(output, picked.config)
    assert fresh.units == tuple(replace(u, source=edits[u.key]) for u in original.units)
    assert codec.render(fresh, {u.key: u.source for u in original.units}, picked.config) == data
    with pytest.raises(FormatError):
        codec.parse(output, codec.native_config)
    with pytest.raises(FormatError):
        codec.render(previous, edits, picked.config)


def test_stock_marks_preserve_language_tags_and_labels(stock):
    codec, lang, text, old, indices = stock
    doc = codec.parse(_raw(text), codec.marks_config)
    for field in ('*anchor', '[else]', '朝' if lang == 'en' else 'Morning',
                  '[clearsg]' if lang == 'en' else 'exp="x"'):
        with pytest.raises(FormatError):
            codec.parse(_raw(text.replace(field, 'other')), codec.marks_config)
    for value in ('*route', '[call]', '[r]', '@iscript', 'x\nz', 'a\\b', 'X' * 257,
                  'input ', '%x', '&expr', 'a$b', ';comment', ''):
        with pytest.raises(FormatError):
            codec.render(doc, {doc.units[1].key: value}, codec.marks_config)
    with pytest.raises(FormatError):
        codec.parse(_raw(text), {'variant': 'seven-days-stock-other-marks-v1'})
