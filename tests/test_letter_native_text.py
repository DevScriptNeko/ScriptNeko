# SPDX-License-Identifier: GPL-3.0-only
import pytest
from plugins.vn_unity_container.letter_native_text import LetterNativeText, CONFIG
from plugins.vn_unity_container.letter_xml_dialogue import LetterXmlDialogue, VARIANT
from plugins.vn_unity_container.simple_textasset import encode, decode
from scriptneko.sdk import FormatError
import struct


def asset(body):
    name = b'native-test'
    raw = struct.pack('<I', len(name)) + name
    raw += b'\0' * (-len(raw) % 4)
    body = body.encode('utf8')
    return raw + struct.pack('<I', len(body)) + body + b'\0' * (-(len(raw) + 4 + len(body)) % 4)


def fixture():
    return asset('<VNStageData><items>'
        '<VNItem id="1" idx="10" name="Alice" vntext="[i] A spoken line [/i]" variable1="voice-10"/>'
        '<VNItem id="3" idx="11" name="unused-editor-name" vntext="Your question?"/>'
        '<VNItem id="4" idx="12" vntext="Choose this &amp; continue" variable1="branch_7"/>'
        '<VNItem id="0" idx="13" name="Draft" vntext="Inactive editor text"/>'
        '<VNItem id="39" idx="14" vntext="localization-key"/>'
        '<VNItem id="1" idx="15" name="Alice" vntext=""/>'
        '</items></VNStageData>')


def test_native_fields_and_mixed_edit_preserve_actor_branch_and_opaque_commands():
    codec = LetterNativeText()
    raw = fixture()
    doc = codec.parse(raw, CONFIG)
    assert [u.speaker for u in doc.units] == ['Alice', None, None]
    assert len(LetterXmlDialogue().parse(raw, {'variant': VARIANT}).units) == 1
    assert codec.render(doc, {}, CONFIG) is raw
    changes = {u.key: 'QA ' + u.source for u in doc.units}
    fresh_raw = codec.render(doc, changes, CONFIG)
    fresh = codec.parse(fresh_raw, CONFIG)
    assert [(u.key, u.source, u.speaker) for u in fresh.units] == [(u.key, changes[u.key], u.speaker) for u in doc.units]
    native = decode(fresh_raw).text
    assert 'variable1="branch_7"' in native
    assert 'variable1="voice-10"' in native
    assert 'name="unused-editor-name"' in native
    assert 'vntext="Inactive editor text"' in native
    assert 'vntext="localization-key"' in native


@pytest.mark.parametrize('value', ['A spoken line', '[/i] A line [i]', '[b] [i] A [/i] [/b]', '<b>unsafe</b>'])
def test_style_tokens_and_raw_markup_cannot_be_replaced(value):
    codec = LetterNativeText()
    doc = codec.parse(fixture(), CONFIG)
    with pytest.raises(FormatError):
        codec.render(doc, {doc.units[0].key: value}, CONFIG)


def test_foreign_snapshot_and_legacy_config_refused():
    codec = LetterNativeText()
    raw = fixture()
    with pytest.raises(FormatError):
        codec.parse(raw, {'variant': VARIANT})
    legacy = LetterXmlDialogue().parse(raw, {'variant': VARIANT})
    with pytest.raises(FormatError):
        codec.render(legacy, {legacy.units[0].key: 'QA ' + legacy.units[0].source}, CONFIG)
