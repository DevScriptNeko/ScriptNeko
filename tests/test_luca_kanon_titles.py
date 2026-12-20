"""Owned title table and ruby fixtures for the exact Kanon adapters."""

from struct import pack

import pytest

from plugins.vn_luca.kanon_story import KanonStory
from plugins.vn_luca.kanon_title import ruby_editable, title_document
from plugins.vn_luca.voice_story import LucaVoiceStory
from scriptneko.sdk import FormatError


def record(identifier, caption):
    text = caption.encode('utf-16-le')
    return pack('<HBBHH', 10 + len(text), 29, 0, identifier, len(text) // 2) + text + b'\0\0'


def test_title_rows_select_only_pinned_locale_and_keep_original_ids():
    table = b''.join(record(identifier, 'Owned title ' + str(identifier)) for identifier in range(201, 303))
    for language, beginning in (('jp', 201), ('en', 202), ('cn', 203)):
        result = title_document(f'owned:{language}', table, table, language)
        assert result.raw == table
        assert tuple(unit.key for unit in result.units) == tuple(f'title-{i}' for i in range(beginning, 303, 3))


def test_title_rows_reject_unexpected_id_with_valid_looking_record_framing():
    table = b''.join(record(identifier, 'Owned') for identifier in [200, *range(202, 303)])
    with pytest.raises(FormatError, match='sequential locale triplets'):
        title_document('owned:en', table, table, 'en')


def test_ruby_requires_complete_unchanged_base_and_reading():
    source = 'Owned A $[Base$/Reading$] Owned C'
    assert ruby_editable(source, 'New A $[Base$/Reading$] New C')
    assert not ruby_editable(source, 'New A $[New Base$/Reading$] New C')
    assert not ruby_editable(source, 'New A $[Base$/New Reading$] New C')
    assert not ruby_editable(source, 'New A $[BaseReading$] New C')
    assert not ruby_editable(source, None)
    assert not ruby_editable('A $A B $[Base$/Reading$] C', 'A $[Base$/Reading$] B $A C')


def test_host_extension_does_not_change_legacy_member_projection():
    original = LucaVoiceStory()
    candidate = KanonStory('ja', 'ja', 'jp')
    assert original.project_name('_varstr') == '_varstr'
    assert candidate.project_name('_varstr') == '_varstr.kanscript'
