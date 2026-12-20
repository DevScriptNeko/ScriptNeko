# SPDX-License-Identifier: GPL-3.0-only
"""Validate read-only speaker additions and encode exact MGSC edits from local stock."""

from hashlib import sha256

from scriptneko.game_patches.delta import BLOCK
from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError
from scriptneko.sdk import FormatError, GameAssetError

from .higurashi4_scene_stock_delta import exact, require
from . import short_stock_delta


PROFILE = ('profile_higurashi4_scene_labels:steam-en-stock-direct-introductions','1.4.0')
PREFIX = 'HigurashiEp04_Data/StreamingAssets/CompiledScripts/'
PROFILE_WITH_SHORT = ('profile_higurashi4_scene_labels:steam-en-stock-introductions-with-short-story', '1.5.0')
SHORT = 'HigurashiEp04_Data/StreamingAssets/CompiledScripts/hima_tips_10.mg'
SHORT_SHA256 = 'd2b757d508354d31cf03144c61534e056e7f87e0fb665806a24845ab0d0fc33a'


def applies(item, stock):
    return item['name'] == item['path'] and item['name'].startswith(PREFIX) and item['name'][len(PREFIX):] in stock


def short_applies(profile, name, destination):
    return (profile.get('profile_id'),profile.get('version')) == PROFILE_WITH_SHORT and name == destination == SHORT


def write(item, original, target, output, check, *, adapter, stock, short=False):
    member = item['name'][len(PREFIX):]
    size, pin = stock[member]
    output_size = item['output']['size']
    if item['original'] != {'size': size, 'sha256': pin}:
        raise PatchError('source_changed')
    if short:
        if item['name'] != SHORT or (size,pin) != (13872,SHORT_SHA256) or output_size != size:
            raise PatchError('invalid_outputs')
    elif size < BLOCK:
        raise PatchError('invalid_outputs')
    try:
        require(output_size == size, 'Stock-relative Ch.4 introductory text must keep the existing byte extent')
        before, after = (exact(stream, 0, size) for stream in (original, target))
        config = {'app': '526490', 'script': member, 'language': 'en'}
        first, second = adapter.parse(before, config), adapter.parse(after, config)
        require(first.state.origin == second.state.origin and first.state.length == second.state.length
                and first.state.pointers == second.state.pointers, 'Unexpected Ch.4 compiled file structure change')
        translations = {}
        for old, new in zip(first.units, second.units, strict=True):
            check()
            require((old.key, old.speaker) == (new.key, new.speaker), 'An exact native speaker cue changed')
            if old.source != new.source:
                require(len(old.source.encode('utf8')) == len(new.source.encode('utf8')),
                        'The stock-relative Ch.4 transcript requires fixed-width text replacement')
                translations[old.key] = new.source
        require(translations and adapter.render(first, translations, config) == after, 'Unexplained native script bytes changed')
        japanese = config | {'language': 'ja'}
        require(adapter.parse(before, japanese).units == adapter.parse(after, japanese).units,
                'Unselected Japanese source text changed')
        start = next(i for i, (a, b) in enumerate(zip(before, after, strict=True)) if a != b)
        end = size - next(i for i, (a, b) in enumerate(zip(reversed(before), reversed(after), strict=True)) if a != b)
        copies = tuple(span for span in ((0, 0, start), (end, end, size - end)) if span[2])
    except (ValueError, FormatError, GameAssetError) as error:
        raise PatchError('invalid_outputs') from error
    if short:
        result = {'original_sha256': sha256(before).hexdigest(), 'output_sha256': sha256(after).hexdigest()}
        if result['original_sha256'] != pin or result['output_sha256'] != item['output']['sha256']:
            raise PatchError('invalid_outputs')
        output.write(short_stock_delta.encode(before, after))
        return result
    result = encode(original, target, output, size, output_size, copies, checkpoint=check)
    if result['original_sha256'] != pin or result['output_sha256'] != item['output']['sha256'] or result['literal_bytes']:
        raise PatchError('invalid_outputs')
    return result
