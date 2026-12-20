# SPDX-License-Identifier: GPL-3.0-only
"""Use the shipped STRG scope and native reference chains on owned bytes."""
from struct import pack_into, unpack_from

import pytest

from scriptneko.sdk import FormatError, GameAssetError
from plugins.vn_gamemaker_red_strings.native_reviewed_ui_archive import reviewed_scope
from plugins.vn_gamemaker_red_strings.strg_display_literals import StrgDisplayLiterals, VARIANT
from test_red_strings_name_display_hook import fixture


def test_reviewed_display_and_fact_fields_never_alias_control_or_lookup_names():
    scope = reviewed_scope()
    fields = {item['id']: item for item in scope['fields']}
    frozen = set(map(int, scope['frozen_control_sha256']))
    assert len(fields) == len(scope['fields']) == 151
    assert len(frozen) == 5 and scope['caption']['control_id'] in frozen
    assert frozen.isdisjoint(fields)
    assert sum(item['role'] == 'direct_display_argument' for item in fields.values()) == 101
    assert [i for i, item in fields.items() if item['role'] == 'legacy_fact_prose'] == [2604, 2605]


def test_lookup_references_follow_their_own_calls_even_with_an_intervening_call():
    raw, hook = fixture()
    changed = hook.apply(raw)
    # Both functions consume one argument. Only the typed reference chain
    # distinguishes a translate call from a nearby instance_exists call.
    assert unpack_from('<II', changed, 1404) == (3, 696)
    assert unpack_from('<II', changed, 1424) == (2, 720)
    for at, target in ((696, 1120), (1120, 1140), (720, 1360)):
        assert unpack_from('<II', changed, at) == (0xd9020001, target - at)
    assert unpack_from('<II', changed, 1140) == (0xd9020001, 11)
    assert unpack_from('<II', changed, 1360) == (0xd9020001, 12)
    bad = bytearray(changed)
    pack_into('<I', bad, 696 + 4, 720 - 696)
    with pytest.raises(GameAssetError) as error:
        hook.normalize(bytes(bad))
    assert error.value.code == 'reference'


def test_repeated_array_reads_keep_assignment_order_names_and_unrelated_literal():
    raw, hook = fixture()
    changed = hook.apply(raw)
    # The assignment to text lies between two reads of args. Each list must
    # retain its own terminal name ID and the original reference flags.
    assert unpack_from('<II', changed, 1512) == (2, 704)
    assert unpack_from('<II', changed, 1552) == (3, 688)
    assert unpack_from('<II', changed, 704) == (0x45550082, 0xa0000000 | (1300 - 704))
    assert unpack_from('<II', changed, 1300) == (0xc005ffff, 0xa0000000 | 13)
    for at, target in ((688, 744), (744, 1320)):
        assert unpack_from('<II', changed, at) == (0xc0050000, target - at)
    assert unpack_from('<II', changed, 1320) == (0xc105fff9, 0xa0000000 | 14)
    assert unpack_from('<II', changed, 752) == unpack_from('<II', raw, 744) == (0xc0060000, 7)
    assert hook.normalize(changed) == (raw, True)
    for at, reference in ((688, 704 - 688), (1320, 0xa0000000 | 13)):
        bad = bytearray(changed)
        pack_into('<I', bad, at + 4, reference)
        with pytest.raises(GameAssetError) as error:
            hook.normalize(bytes(bad))
        assert error.value.code == 'reference'


def test_plain_display_slashes_handles_brackets_and_layout_are_not_ute_tokens():
    codec = StrgDisplayLiterals(); cfg = {'variant': VARIANT}
    raw = b'  VOMOD//PROFILES#@owned_handle\r\nType VOICE_[CHAR] here.  '
    doc = codec.parse(raw, cfg)
    assert [u.source for u in doc.units] == ['VOMOD//PROFILES', '@owned_handle', 'Type VOICE_[CHAR] here.']
    changes = {u.key: u.source + ' owned translation' for u in doc.units}
    output = codec.render(doc, changes, cfg)
    assert output.startswith(b'  ') and output.endswith(b'  ') and b'#' in output and b'\r\n' in output
    assert [u.source for u in codec.parse(output, cfg).units] == list(changes.values())
    assert codec.render(doc, {}, cfg) == raw
    for value in ('new#layout', 'new\nline', 'zero\0byte', 'astral\U0001f600'):
        with pytest.raises(FormatError): codec.render(doc, {doc.units[0].key: value}, cfg)
