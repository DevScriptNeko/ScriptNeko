# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
import json
import pytest
from scriptneko.sdk import FormatError
from plugins.vn_unity_container.opus_localization import OpusLocalizationEnglish, VARIANT
from plugins.vn_unity_container.opus_story import PROJECTION
from plugins.vn_unity_container.simple_textasset import decode
from tests.test_opus_story import fixture, field, UID

CONFIG = {'variant': VARIANT, 'table': 'StoryLocalization'}


def test_multiple_literals_same_string_keep_all_controls_locales_actor_and_line_breaks():
    original = 'Hello <color=#fff>[actor]</color>\r\nThere {0}, 50% done %NATIVE_KEY%.'
    names = json.dumps({UID: 'Native_Actor'}).encode()
    envelope = PROJECTION + len(names).to_bytes(4, 'little') + names
    raw = envelope + fixture(english=original)
    codec = OpusLocalizationEnglish()
    doc = codec.parse(raw, CONFIG)
    assert len(doc.units) >= 4
    assert all(u.speaker == 'Native_Actor' for u in doc.units)
    assert codec.render(doc, {}, CONFIG) == raw
    targets = {u.key: u.source + ' changed' for u in doc.units}
    built = codec.render(doc, targets, CONFIG)
    fresh = codec.parse(built, CONFIG)
    assert [(u.key, u.source, u.speaker) for u in fresh.units] == [(u.key, targets[u.key], u.speaker) for u in doc.units]
    before = json.loads(decode(raw[len(envelope):]).text)[0]
    after = json.loads(decode(built[len(envelope):]).text)[0]
    assert after['uid'] == before['uid']
    assert after['fields']['Text_JP'] == before['fields']['Text_JP']
    for control in ('<color=#fff>', '[actor]', '</color>', '\r\n', '{0}', '%NATIVE_KEY%'):
        assert after['fields']['Text_EN'].count(control) == original.count(control)


def test_explicit_ui_field_selection_and_numeric_literals():
    cells = {f'{key}_{language}': 'owned' for key in ('Name', 'BuildDescription') for language in ('EN', 'JP', 'CHS', 'CHT')}
    cells.update(Name_EN='123', BuildDescription_EN='Build [nativeVariable] now')
    raw = field(b'SheetRecipeLocalization') + field(json.dumps([{'id': 17, 'fields': cells}]).encode())
    codec = OpusLocalizationEnglish()
    config = {'variant': VARIANT, 'table': 'SheetRecipeLocalization'}
    doc = codec.parse(raw, config)
    assert doc.units[0].source == '123'
    result = codec.render(doc, {doc.units[0].key: '456'}, config)
    parsed = json.loads(decode(result).text)[0]
    assert parsed['id'] == 17
    assert parsed['fields']['Name_EN'] == '456'
    assert parsed['fields']['Name_JP'] == 'owned'


def test_schema_snapshot_and_control_injection_rejected():
    codec = OpusLocalizationEnglish()
    raw = fixture(english='Hello')
    doc = codec.parse(raw, CONFIG)
    for target in ('new [variable]', '<b>new</b>', 'bad\nline', '%new%', 'bad\x00text'):
        with pytest.raises(FormatError):
            codec.render(doc, {doc.units[0].key: target}, CONFIG)
    with pytest.raises(FormatError):
        codec.parse(raw, {'variant': VARIANT, 'table': 'UnknownLocalization'})
    with pytest.raises(FormatError):
        codec.parse(raw, {'variant': VARIANT, 'table': 'SheetItemsLocalization'})
    with pytest.raises(FormatError):
        codec.parse(fixture(duplicate=True), CONFIG)
    with pytest.raises(FormatError):
        codec.render(replace(doc, state=None), {}, CONFIG)


def test_typed_location_revolution_display_retains_backspace_scalar_exactly():
    from plugins.vn_unity_container.opus_localization import TABLES
    table = 'SheetLocLocalization'
    cells = {field: 'owned' for field in TABLES[table][1]}
    cells['Revolution_EN'] = 'Before\x08after'
    raw = field(table.encode()) + field(json.dumps([{'id': 1, 'fields': cells}]).encode())
    codec = OpusLocalizationEnglish()
    config = {'variant': VARIANT, 'table': table}
    doc = codec.parse(raw, config)
    selected = [u for u in doc.units if ':Revolution_EN:' in u.key]
    assert [u.source for u in selected] == ['Before', 'after']
    result = codec.render(doc, {selected[0].key: 'Longer before', selected[1].key: 'translated after'}, config)
    value = json.loads(decode(result).text)[0]['fields']['Revolution_EN']
    assert value == 'Longer before\x08translated after'
    assert value.count('\x08') == 1
    assert '\x08' not in ''.join(u.source for u in codec.parse(result, config).units)
    with pytest.raises(FormatError):
        codec.render(doc, {selected[0].key: 'injected\x08control'}, config)
    assert not codec.parse(fixture(english='Before\x08after'), CONFIG).units
