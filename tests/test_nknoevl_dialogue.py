# SPDX-License-Identifier: GPL-3.0-only
from codecs import BOM_UTF8

import pytest

from plugins.vn_nknoevl.dialogue import NKDialogue, VARIANT
from scriptneko.sdk import FormatError


def test_native_name_calls_links_literal_dialogues_and_stops_at_bookmarks():
    cfg = {'variant': VARIANT, 'actors': {'앨리스': 'alice'}}
    raw = BOM_UTF8 + (
        '스크립트 이름.txt 앨리스\r\n'
        '보이스 test.wav\r\n'
        ' 대사 Hello {{player}}. \r\n'
        '대사새줄\r\n'
        '대사잇기 Second line.\r\n'
        '북마크 branch\r\n'
        '대사 No actor.\r\n'
    ).encode()
    codec = NKDialogue()
    doc = codec.parse(raw, cfg)
    a, b, c = doc.units
    assert [u.speaker for u in doc.units] == ['alice', 'alice', None]
    assert codec.render(doc, {}, cfg) is raw
    with pytest.raises(FormatError, match='original variable markers'):
        codec.render(doc, {a.key: 'Missing placeholder.'}, cfg)
    edited = codec.render(doc, {a.key: 'Cześć {{player}}.'}, cfg)
    expected = raw.replace(b'Hello {{player}}.', 'Cześć {{player}}.'.encode())
    assert edited == expected
    assert codec.parse(edited, cfg).units[1:] == (b, c)
