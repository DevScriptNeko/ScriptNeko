# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative transport for the four exact Chrono archives in option 1.4."""
from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError


PROFILE = ('profile_chrono_jotter_speakers:local-exact-kag-interface-and-prepared-wmv3', '1.4.0')
SIX_FILM_PROFILE = ('profile_chrono_jotter_speakers:local-exact-full-stills-and-six-prepared-wmv3', '1.5.0')
from .chrono_media_contract import ADDITIONAL_ROLE_PROFILE, LITERAL_ROLE_PROFILE, CUMULATIVE_PAGE_ROLE_PROFILE, NONFILM_UI_PROFILE, PAGE_ROLE_PROFILE, ROLE_PROFILE


SIX_FILM_PROFILES = (SIX_FILM_PROFILE, ROLE_PROFILE, ADDITIONAL_ROLE_PROFILE, LITERAL_ROLE_PROFILE, PAGE_ROLE_PROFILE, CUMULATIVE_PAGE_ROLE_PROFILE, NONFILM_UI_PROFILE)
PROFILES = (PROFILE, *SIX_FILM_PROFILES)
FIELD = 'chrono_combined_stock_extents'
STOCK = {
    'Data.xp3': (1887121650, 'bd416a5fd48c97a4f0920356bdeb6a8fb2948470b9e04609ad0955f14be4731b'),
    'face.xp3': (1493388018, '0bc7645ca4f788df0d619f57cb0e032296f1a76fe2ffdf6e9c0033b13f0d4c73'),
    'others.xp3': (1614223038, '7ae7c88f435ec8f4c499ea09931a5b421cceaf09f949d2f03f22ff9097447f19'),
    'rule.xp3': (1186059821, '418c722ff7bf5a9aa3823ff5ec6c696c769bc27e9300919341c0ee8bec4bc741'),
}
MAX_ADDED = 256 * 1024**2


def matches(profile, item):
    if (profile['profile_id'], profile['version']) not in PROFILES:
        return False
    name = item['name']
    stock = STOCK.get(name)
    if (stock is None or item['path'] != name
            or (item['original']['size'], item['original']['sha256']) != stock):
        raise PatchError('source_changed')
    if not stock[0] < item['output']['size'] <= stock[0] + MAX_ADDED:
        raise PatchError('invalid_outputs')
    return True


def write(item, original, target, wire, spans, checkpoint):
    size = item['original']['size']
    if spans is None:
        spans = ((0, 0, 11), (19, 19, size - 19))
    if (type(spans) is not tuple or not (2 <= len(spans) < 60_000)
            or spans[:2] != ((0, 0, 11), (19, 19, size - 19))):
        raise PatchError('invalid_outputs')
    result = encode(original,target,wire,size,item['output']['size'],spans,checkpoint)
    if (result['original_sha256'] != item['original']['sha256']
            or result['output_sha256'] != item['output']['sha256'] or result['literal_bytes']):
        raise PatchError('output_changed')
    return result
