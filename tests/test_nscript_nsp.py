"""Synthetic native NScript language branches and read-only name dependency."""
from io import BytesIO
from struct import pack

import pytest

from plugins.vn_nscript_nsp.dialogue import NspDialogue, VARIANT as DIALOGUE, split
from plugins.vn_nscript_nsp.native import encoded_string, parse_native
from plugins.vn_nscript_nsp.package import NAMES, NspScriptSet, VARIANT as PACKAGE
from scriptneko.sdk import FormatError, GameAssetError, NativePackageContext


def compiled(code, strings, commands=(), labels=()):
    table = b''.join(encoded_string(s) for s in (*strings, *commands))
    tail = b''.join(encoded_string(label) + pack('<I', offset) for label, offset in labels)
    return pack('<8s5I', b'NSCRIPT!', len(code), len(strings), len(commands), len(labels), 0) + code + table + tail


def language(slot, body, start=0):
    return b'\x08\x03' + pack('<II', slot, start + 10 + len(body)) + body


def name_table():
    name = b'\x00\x00\x00\x01\x03' + pack('<I', 1)
    return compiled(language(0, name), ('en', 'Avery'), ('name',), (('speaker', 0),))


def story():
    speak = b'\x00\x00\x00\x00'
    text = b'\x01\x01\x03' + pack('<I', 2)
    first = language(0, speak + text)
    second = language(1, speak + text, len(first))
    return compiled(first + second, ('en', 'jp', 'Shared literal'), ('speaker',))


def test_retargeted_literal_does_not_change_the_other_language_slot():
    raw = story()
    codec = NspDialogue()
    english = {'variant': DIALOGUE, 'locale': 'en'}
    japanese = {'variant': DIALOGUE, 'locale': 'jp'}
    document = codec.parse(raw, english)
    unit, = document.units
    assert codec.render(document, {}, english) == raw
    edited = codec.render(document, {unit.key: 'Longer UTF-8 test żółć'}, english)
    assert codec.parse(edited, english).units[0].source == 'Longer UTF-8 test żółć'
    assert codec.parse(edited, japanese).units[0].source == 'Shared literal'
    assert parse_native(edited).strings[:3] == parse_native(raw).strings
    with pytest.raises(FormatError, match='boundary'):
        parse_native(raw[:28] + raw[28:34] + pack('<I', 3) + raw[38:])


def test_package_uses_native_display_name_and_keeps_name_file_unchanged():
    scene = 'RGD/script/compiled/session1_1.nsp'
    old_names = name_table()
    sources = {NAMES: BytesIO(old_names), scene: BytesIO(story())}
    codec = NspScriptSet()
    package = {'variant': PACKAGE, 'locale': 'en'}
    fmt = {'variant': DIALOGUE, 'locale': 'en'}
    context = NativePackageContext('en', 'pl')
    index = codec.inspect(sources, package, context=context)
    key = next(member.key for member in index.members if member.name == scene)
    output = BytesIO()
    codec.read_member(sources, index, key, output, package, context=context)
    format_codec = NspDialogue()
    document = format_codec.parse(output.getvalue(), fmt)
    unit, = document.units
    assert unit.speaker == 'Avery'
    rendered = format_codec.render(document, {unit.key: 'Edited text'}, fmt)
    outputs = {name: BytesIO() for name in sources}
    codec.rebuild(sources, index, {key: BytesIO(rendered)}, outputs, package, context=context)
    assert outputs[NAMES].getvalue() == old_names
    assert outputs[scene].getvalue() == split(rendered)[1]
    with pytest.raises(GameAssetError, match='speaker metadata'):
        codec.rebuild(sources, index, {key: BytesIO(story())},
                      {name: BytesIO() for name in sources}, package, context=context)
