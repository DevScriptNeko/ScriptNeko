# SPDX-License-Identifier: GPL-3.0-only
from struct import pack
from dataclasses import replace
import pytest
from scriptneko.sdk import FormatError
from plugins.vn_unity_container.corpse_factory import PREFIX, packed
from plugins.vn_unity_container.corpse_factory_literals import CorpseFactoryLiterals, VARIANT, template
from plugins.vn_unity_container.corpse_factory_ui import CorpseFactoryUi
from plugins.vn_unity_container.corpse_factory_ui_text import CorpseFactoryUiText


def spot(name=''):
    return packed(name) + pack('<II', 0, 0)


def parameter(value='', *, boolean=False, dynamic='', expressions=()):
    native = pack('<I', value) if boolean else packed(value)
    return native + pack('<I', 1) + spot() + packed(dynamic) + pack('<I', len(expressions)) + b''.join(map(packed, expressions))


def command(kind, value, *, dynamic='', expressions=(), actor=''):
    raw = b''.join(map(packed, (kind, 'Naninovel.Commands', 'Elringus.Naninovel.Runtime')))
    raw += parameter(1, boolean=True) + parameter() + spot('Script_Act_00')
    raw += parameter(value, dynamic=dynamic, expressions=expressions)
    if kind == 'PrintText':
        raw += parameter() + parameter(actor)
    return raw


def script(*commands):
    return PREFIX + packed('Script_Act_00') + pack('<III', 1, 0, 1) + b''.join(commands)


def test_native_rich_text_choices_dynamic_prose_and_authors_survive_growth():
    raw = script(command('PrintText', 'Hello <b>friend</b>.', actor='HERO'),
                 command('AddChoice', 'Go home'),
                 command('PrintText', '', dynamic='Score = {Score}.', expressions=('{Score}',)))
    codec = CorpseFactoryLiterals(); config = {'variant': VARIANT}
    doc = codec.parse(raw, config)
    assert [u.source for u in doc.units] == ['Hello ', 'friend', '.', 'Go home', 'Score = ', '.']
    assert [u.speaker for u in doc.units] == ['HERO', 'HERO', 'HERO', None, None, None]
    assert codec.render(doc, {}, config) == raw
    targets = {u.key: u.source + ' translated' for u in doc.units}
    result = codec.render(doc, targets, config)
    fresh = codec.parse(result, config)
    assert [u.source for u in fresh.units] == list(targets.values())
    assert template(fresh) == template(doc)
    assert packed('{Score}') in result
    with pytest.raises(FormatError):
        codec.render(doc, {doc.units[0].key: 'unsafe {NewExpression}'}, config)
    with pytest.raises(FormatError):
        codec.render(replace(doc, units=()), targets, config)
    bad = script(command('PrintText', '', dynamic='{Score}', expressions=('{Other}',)))
    with pytest.raises(FormatError):
        codec.parse(bad, config)


def test_managed_ui_preserves_keys_refs_and_entire_uninterpreted_event():
    codec = CorpseFactoryUi(); config = {'variant': codec.variant}
    event = b'owned event data'.ljust(104, b'!')
    raw = pack('<iqIiq', 0, 1234, 1, 1, 144) + packed('') + packed('DefaultUI') + packed('OwnedLabel') + packed('Open <b>settings</b>') + event
    doc = codec.parse(raw, config)
    assert [u.source for u in doc.units] == ['Open ', 'settings']
    out = codec.render(doc, {doc.units[1].key: 'translated settings'}, config)
    assert out.endswith(event) and packed('OwnedLabel') in out
    assert template(codec.parse(out, config)) == template(doc)
    bad = bytearray(raw); bad[20] ^= 1
    with pytest.raises(FormatError):
        codec.parse(bytes(bad), config)


def test_ugui_and_tmp_native_initial_text_keep_style_events_and_tails():
    codec = CorpseFactoryUiText(); config = {'variant': codec.variant}
    for script_id, font, tail in ((595, bytes(56), b''), (1044, bytes(56), bytes(16)),
                                  (1597, b'', b'opaque'.ljust(408, b'!')),
                                  (1491, b'', b'opaque'.ljust(492, b'!'))):
        graphic = bytes(12 + 16) + pack('<I', 1) + bytes(16) + pack('<II', 1, 0)
        raw = pack('<iqIiq', 0, 1234, 1, 1, script_id) + packed('') + graphic + font + packed('Hello <b>UI</b>') + tail
        doc = codec.parse(raw, config)
        assert codec.render(doc, {}, config) == raw
        out = codec.render(doc, {doc.units[1].key: 'translated UI'}, config)
        assert template(codec.parse(out, config)) == template(doc)
        assert out.endswith(tail) if tail else True
        assert raw[:88 + len(font)] == out[:88 + len(font)]
        bad = bytearray(raw); bad[84] = 1
        with pytest.raises(FormatError):
            codec.parse(bytes(bad), config)
