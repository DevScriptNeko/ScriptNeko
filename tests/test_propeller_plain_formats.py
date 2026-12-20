# SPDX-License-Identifier: GPL-3.0-only

from io import BytesIO
from struct import pack, unpack_from

import pytest

from plugins.vn_propeller_plain.mpk import CONFIG as MPK, MASK, PropellerMpk
from plugins.vn_propeller_plain.msc import CONFIG as MSC, TokyoBabelMsc
from scriptneko.sdk import FormatError, GameAssetError


def field(value):
    return pack('<I', len(value)) + value


def script():
    voice = b'\x06\x02' + field(b'v\\SOR001.ogv')
    message = b'\x05\0' + pack('<BI', 0, 1) + field(b'Hello_rworld.')
    destination = len(voice) + len(message)
    header = b'\0\0' + pack('<II', 23, 9) + pack('<BII', 0, 1, destination) + pack('<I', 0)
    jump = b'\x00\x02' + pack('<BI', 0, 1)
    return header + voice + message + jump


def test_plain_msc_preserves_voice_and_relocates_native_jump_target():
    codec = TokyoBabelMsc()
    before = codec.parse(script(), MSC)
    unit, = before.units
    assert unit.speaker == 'Sorami'
    assert codec.render(before, {}, MSC) == script()
    change = codec.render(before, {unit.key: 'Hello_rthere.'}, MSC)
    assert unpack_from('<I', change, 15)[0] == len(change) - 7 - 23
    assert change[-7:] == script()[-7:]
    assert codec.parse(change, MSC).units[0].speaker == 'Sorami'
    with pytest.raises(FormatError):
        codec.render(before, {unit.key: 'No markup'}, MSC)


def archive(body):
    names = pack('<32sII', b'\\scene.msc', 8, len(body)).translate(MASK)
    return pack('<II', 8 + len(body), 1) + body + names


def test_mpk_preserves_terminal_directory_and_rejects_protected_msc():
    codec = PropellerMpk()
    original = archive(script())
    stream = BytesIO(original)
    index = codec.inspect(stream, MPK)
    unchanged = BytesIO()
    codec.rebuild(stream, index, {}, unchanged, MPK)
    assert unchanged.getvalue() == original
    candidate = script() + b'\0\x04'
    output = BytesIO()
    key = index.members[0].key
    codec.rebuild(stream, index, {key: BytesIO(candidate)}, output, MPK)
    assert output.getvalue()[8:8 + len(script())] == script()
    result = BytesIO()
    codec.read_member(output, codec.inspect(output, MPK), key, result, MPK)
    assert result.getvalue() == candidate
    protected = BytesIO(archive(b'\x88\x88anything'))
    with pytest.raises(GameAssetError):
        codec.read_member(protected, codec.inspect(protected, MPK), key, BytesIO(), MPK)
