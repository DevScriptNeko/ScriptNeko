"""Exercise WRD text growth and conservative native speaker projection."""
from struct import pack

import pytest

from scriptneko.sdk import FormatError
from plugins.vn_drv3.wrd_text import VARIANT, WrdInlineText, encode_record

CONFIG = {'variant': VARIANT}


def fixture(commands, *, label_offset=0):
    end = 32 + len(commands)
    label_names = end + 2
    parameters = label_names + 3
    parameter_data = b'\x09C001_Test\0\x09C002_Test\0'
    text_at = parameters + len(parameter_data)
    return (pack('<4H6I', 2, 1, 2, 0, 0, end, end, label_names, parameters, text_at)
            + commands + pack('<H', label_offset) + b'\x01L\0' + parameter_data
            + encode_record('Owned line') + encode_record('Second line') + b'opaque suffix')


def test_wrd_text_growth_reparses_same_commands_and_speaker():
    raw = fixture(bytes.fromhex('701d00007046000070460001'))
    codec = WrdInlineText()
    document = codec.parse(raw, CONFIG)
    assert [unit.speaker for unit in document.units] == ['C001_Test', None]
    assert codec.render(document, {}, CONFIG) == raw
    fresh_raw = codec.render(document, {'0': 'Owned longer line ' * 12 + 'ą'}, CONFIG)
    assert fresh_raw[:document.state[0]] == raw[:document.state[0]]
    assert fresh_raw.endswith(b'opaque suffix')
    fresh = codec.parse(fresh_raw, CONFIG)
    assert fresh.units[0].source == 'Owned longer line ' * 12 + 'ą'
    assert [unit.speaker for unit in fresh.units] == ['C001_Test', None]
    with pytest.raises(FormatError):
        codec.render(document, {'0': 'nul\0value'}, CONFIG)


def test_wrd_declines_ambiguous_and_direct_jump_speakers():
    conflicting = bytes.fromhex('701d000070460000701d000170460000')
    codec = WrdInlineText()
    assert codec.parse(fixture(conflicting), CONFIG).units[0].speaker is None
    direct_entry = bytes.fromhex('701d000070460000')
    assert codec.parse(fixture(direct_entry, label_offset=4), CONFIG).units[0].speaker is None
