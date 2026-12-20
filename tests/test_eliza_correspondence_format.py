# SPDX-License-Identifier: GPL-3.0-only

import pytest

from plugins.vn_zachtronics_text.correspondence import CONFIG, ElizaCorrespondence
from scriptneko.sdk import FormatError


def test_chat_keeps_native_participant_prefix_and_line_endings():
    codec = ElizaCorrespondence()
    raw = b'0: Hello {user}.\r\n1: Goodbye.\r\n'
    before = codec.parse(raw, CONFIG)
    first, second = before.units
    assert first.source == 'Hello {user}.'
    assert codec.render(before, {}, CONFIG) == raw
    assert codec.render(before, {first.key: 'Cześć {user}.'}, CONFIG) == '0: Cześć {user}.\r\n1: Goodbye.\r\n'.encode()
    with pytest.raises(FormatError):
        codec.render(before, {first.key: 'Cześć.'}, CONFIG)
    with pytest.raises(FormatError):
        codec.render(before, {second.key: 'One\nTwo'}, CONFIG)


def test_image_directive_is_preserved_between_translated_paragraphs():
    codec = ElizaCorrespondence()
    raw = b'Greeting\n\n{portrait}\n\nThanks\n'
    before = codec.parse(raw, CONFIG)
    assert [u.source for u in before.units] == ['Greeting', 'Thanks']
    assert codec.render(before, {before.units[-1].key: 'Bye'}, CONFIG) == b'Greeting\n\n{portrait}\n\nBye\n'
