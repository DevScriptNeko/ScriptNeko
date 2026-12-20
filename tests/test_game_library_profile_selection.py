from unittest.mock import patch

import pytest

from scriptneko.adapters.game_library_profile_selection import superseded_selections
from scriptneko.game_assets.catalog import ProfileCatalogError


OLD, NEW, JA = 'milk:legacy', 'milk:current', 'milk:japanese'
BASELINE = frozenset({('native', 'pin')})
RECORDS = {'milk': {'manifest': {'game_profile_catalog': 'catalog.json'}}}


def catalog(target=None):
    return {
        OLD: {'version': '1.2.0', 'superseded_for_detection_by': {'profile_id': target or NEW, 'version': '2.0.0'}},
        NEW: {'version': '2.0.0'}, JA: {'version': '2.0.0'},
    }


def matches(extra=True, root='', pins=BASELINE, version='2.0.0'):
    result = {'old': (OLD, '1.2.0', '', BASELINE), 'ja': (JA, '2.0.0', '', BASELINE)}
    if extra:
        result['new'] = (NEW, version, root, pins)
    return result


@pytest.mark.parametrize(('inputs', 'expected'), (
    (matches(), {'old'}),
    (matches(pins=BASELINE | {('additional', 'hash')}), {'old'}),
    (matches(pins=frozenset({('native', 'changed')})), set()),
    (matches(root='other-root'), set()),
    (matches(extra=False), set()),
    (matches(version='2.1.0'), set()),
))
def test_only_confirmed_source_superset_hides_legacy(inputs, expected):
    with patch('scriptneko.adapters.game_library_profile_selection.read_profile_catalog', return_value=catalog()):
        assert superseded_selections(inputs, RECORDS) == expected


def test_bad_catalog_self_reference_cross_plugin_and_successor_chain_leave_candidates():
    with patch('scriptneko.adapters.game_library_profile_selection.read_profile_catalog', side_effect=ProfileCatalogError):
        assert superseded_selections(matches(), RECORDS) == set()
    chain = catalog()
    for current in (OLD, 'different:profile', 'milk:missing'):
        with patch('scriptneko.adapters.game_library_profile_selection.read_profile_catalog', return_value=catalog(current)):
            assert superseded_selections(matches(), RECORDS) == set()
    chain[NEW]['superseded_for_detection_by'] = {'profile_id': OLD, 'version': '1.2.0'}
    with patch('scriptneko.adapters.game_library_profile_selection.read_profile_catalog', return_value=chain):
        assert superseded_selections(matches(), RECORDS) == set()


def test_independent_plugins_do_not_require_catalog_reads():
    separate = {'old': (OLD, '1.2.0', '', BASELINE), 'new': ('elsewhere:new', '2.0.0', '', BASELINE)}
    with patch('scriptneko.adapters.game_library_profile_selection.read_profile_catalog',
               side_effect=AssertionError('catalog read for a lone match')):
        assert superseded_selections(separate, RECORDS) == set()


@pytest.mark.parametrize('before,after,old_count,new_count', (
    ('profile_cupid_pair:steam-4245590-en', 'profile_cupid_expanded:steam-4245590-en', 22, 105),
    ('profile_cupid_reviewed:steam-4245590-en', 'profile_cupid_expanded:steam-4245590-en', 70, 105),
    ('profile_danganronpa1_scripts:fixed-build-1312478',
     'profile_danganronpa1_combined:fixed-1312478-lin-pak-and-static-art', 1, 4),
    ('profile_gaa_ui:loose-gmd-build-11420760', 'profile_gaa_chronicles:en-11420760', 121, 1912),
))
def test_new_english_recipes_are_installation_specific(before, after, old_count, new_count):
    native = frozenset((str(i), 'original') for i in range(old_count))
    extended = frozenset((str(i), 'original') for i in range(new_count))
    candidates = {'old': (before, '1.0.0', 'same', native)}
    assert superseded_selections(candidates, {}) == set()
    for folder, pins, expected in (
        ('same', extended, {'old'}),
        ('other', extended, set()),
        ('same', extended - {('0', 'original')} | {('0', 'other')}, set()),
        ('same', extended - {(str(new_count - 1), 'original')}, set()),
    ):
        candidates['new'] = (after, '1.0.0', folder, pins)
        assert superseded_selections(candidates, {}) == expected
