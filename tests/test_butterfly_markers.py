# SPDX-License-Identifier: GPL-3.0-only
from struct import pack

import pytest

from plugins.vn_butterfly_pak import plugin as bp


def script(english):
    ja = '@A@abcd'.encode('utf-16-le')
    en = b'@A@' + english.encode('utf-8')
    body = (bytes(2) + pack('<H', len(ja)//2) + ja + bytes(2)
            + pack('<h', -len(en)) + en + bytes(6))
    return pack('<HBB', 4+len(body), 36, 0) + body + bytes(len(body)%2)


def test_control_offsets_and_speaker_preserved():
    codec = bp.Dialogue()
    cfg = {'locale': 'en'}
    source = script('AB$3xyz#\n')
    doc = codec.parse(source, cfg)
    key = doc.units[0].key
    fresh = codec.render(doc, {key: 'ą$3ABC#\n'}, cfg)
    assert fresh == script('ą$3ABC#\n')
    assert codec.parse(fresh, cfg).units[0].speaker == 'A'
    for invalid in ('AB$2xyz#\n', 'A$3Bxyz#\n', 'AB$3xyz #', 'AB$3xyz@@', 'AB$3xy#z\n', 'AB$3xyz# '):
        with pytest.raises(bp.FormatError):
            codec.render(doc, {key: invalid}, cfg)


def test_unknown_dollar_code_can_only_pass_through():
    codec = bp.Dialogue()
    cfg = {'locale': 'en'}
    source = script('A$?')
    doc = codec.parse(source, cfg)
    assert codec.render(doc, {}, cfg) == source
    with pytest.raises(bp.FormatError):
        codec.render(doc, {doc.units[0].key: 'B$?'}, cfg)

