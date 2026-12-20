# SPDX-License-Identifier: GPL-3.0-only
"""Static TAT controls and release selection, synthetic inputs only."""
import pytest

from plugins.vn_cupid_pair.reviewed import ReviewedTat
from scriptneko.sdk import FormatError
from scriptneko.adapters.game_library_profile_selection import superseded_selections


def test_positions_and_control_only_line():
    raw = ('/*\r\nUnused<KW>\r\n*/\r\n｛A｝\r\n// disabled\r\n'
           '#P(25, 100)Hi!<KW><WinClear ON> \r\n'
           'One\r\nTwo\r\n<KW><WinClear ON>\r\n'
           'Text<KW><WinClear ON\n').encode('utf-8-sig')
    codec = ReviewedTat()
    doc = codec.parse(raw, {})
    assert [(u.source, u.speaker) for u in doc.units] == [('Hi!', 'A'), ('One\nTwo', ''), ('Text', '')]
    assert codec.render(doc, {}, {}) == raw
    edits = {doc.units[0].key: 'Hey!', doc.units[1].key: 'A\nB'}
    edited = codec.render(doc, edits, {})
    assert edited == raw.replace(b'Hi!', b'Hey!').replace(b'One\r\nTwo', b'A\r\nB')


@pytest.mark.parametrize('bad', [
    'Lost', 'Hello $a<KW>', '/* $a', '// $a', '#P(12,1) $a', 'Hi $a\nNext', 'Hi $a\x00', 'Hi $a\u2028',
])
def test_control_changes_rejected(bad):
    codec = ReviewedTat()
    doc = codec.parse('Hello $a<KW>\n'.encode('utf-8-sig'), {})
    with pytest.raises(FormatError):
        codec.render(doc, {doc.units[0].key: bad}, {})


@pytest.mark.parametrize('legacy,version,count,new,total', [
    ('profile_cupid_pair:steam-4245590-en', '1.0.0', 22, 'profile_cupid_reviewed:steam-4245590-en', 70),
    ('profile_rose_guns_days_s1_unity:en-exact-steam', '1.0.0', 2628,
     'profile_rose_guns_days_s1_english:en-exact-steam', 2629),
    ('profile_rose_guns_days_s2_shared_script:steam-4514210-en-missions-and-prepared-openings', '1.8.0', 4942,
     'profile_rose_guns_days_s2_english:en-exact-steam', 4943),
    ('profile_gnosia_graphics:windows-steam-build-20264817-native-ui-v1', '1.0.0', 2,
     'profile_gnosia_tables:windows-20264817-en', 2),
    ('profile_paranormasight_graphics:windows-steam-build-20284335-native-ui-v1', '1.0.0', 2,
     'profile_paranormasight_stream:windows-20284335', 2),
])
def test_exact_profile_match_only(legacy, version, count, new, total):
    original = (legacy, version, 'a', set(range(count)))
    upgrade = (new, '1.0.0', 'a', set(range(total)))
    assert superseded_selections({1: original, 2: upgrade}, {}) == {1}
    for other in (('b', upgrade[-1]), ('a', set(range(1, total+1))), ('a', set())):
        assert not superseded_selections({1: original, 2: (*upgrade[:2], *other)}, {})
    assert not superseded_selections({1: original}, {})
