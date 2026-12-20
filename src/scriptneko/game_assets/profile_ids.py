"""Compatibility for the bundled profiles that changed provider IDs.

Only these data-only providers moved. Never alias third-party plugin IDs,
codec IDs or the recipe name after the colon.
"""

_RENAMED = (
    'caffeine_victorias_legacy_graphics',
    'caffeine_zh_hans',
    'caffeine_zh_hant',
    'cinderella_localization',
    'distant_memorajo_combined',
    'everlasting_summer_graphics',
    'expression_amrilato_combined',
    'fatal_twelve_graphics',
    'fault_milestone_one_graphics',
    'fault_milestone_two_graphics',
    'highway_blossoms_graphics',
    'kindred_spirits_graphics',
    'milk_inside_graphics',
    'our_life_graphics',
    'petals_combined',
    'shining_song_starnova_graphics',
)
_CANONICAL = {'profile_gierki_' + name: 'profile_' + name for name in _RENAMED}
_LEGACY = {current: old for old, current in _CANONICAL.items()}


def _alias(identity, mapping):
    if not isinstance(identity, str):
        return identity
    provider, separator, recipe = identity.partition(':')
    if provider not in mapping:
        return identity
    return mapping[provider] + separator + recipe


def canonical_profile_id(identity):
    return _alias(identity, _CANONICAL)


def legacy_profile_id(identity):
    return _alias(identity, _LEGACY)
