# SPDX-License-Identifier: GPL-3.0-only
"""Private stock-relative transport composing the exact Edo source families."""

from hashlib import sha256
import json

from scriptneko.game_patches import edo_full_story_gallery_stock as gallery
from scriptneko.game_patches import edo_full_story_stock as legacy
from scriptneko.game_patches import edo_inline_branch_mixed_stock as story
from scriptneko.game_patches.errors import PatchError

from . import edo_english_dictionary_stock as dictionary


IDENTITY = ('profile_hakuoki_edo_blossoms:windows-733340-en-complete-stcm-inline-game-and-dictionary', '2.23.0')
SOURCE_PIN = 'ec9ff9b0d1820f72370b9e79ffc87f5bba857a9aed99d94d89deae419874d128'
PINS = gallery.selected_story.PINS | gallery.game01.PINS | gallery.game45.PINS | gallery.final_game.PINS | {
    dictionary.STORY: dictionary.STOCK}
STORY = legacy.STORY
require = legacy.require


def selected(profile, plan, outputs, extras):
    roles = (profile.get('profile_id'), profile.get('version')) == ('profile_hakuoki_edo_blossoms:windows-733340-en-inline-branch-roles', '2.26.0')
    if roles:
        wire = json.dumps(profile['sources'], ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
        require(sha256(wire).hexdigest() == '33468a8ed7399898695a443f043c37f5f36613ede51ede63e0307b1f35439d19')
        source, *rest = profile['sources']
        rules = [dict(r, codec=dict(r['codec'], codec_id=story.FORMAT)) for r in source['rules']]
        profile = dict(profile, profile_id=IDENTITY[0], version=IDENTITY[1], sources=[dict(source, rules=rules), *rest])
    reactions = (profile.get('profile_id'), profile.get('version')) == ('profile_hakuoki_edo_blossoms:windows-733340-en-quoted-reactions', '2.25.0')
    if reactions:
        wire = json.dumps(profile['sources'], ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
        require(sha256(wire).hexdigest() == '0398692412f5aa559ddffb0a977b394ea6ea3cde08e3240f59857498384692aa')
        source, *rest = profile['sources']
        rules = [dict(r, codec=dict(r['codec'], codec_id=story.FORMAT)) for r in source['rules']]
        profile = dict(profile, profile_id=IDENTITY[0], version=IDENTITY[1], sources=[dict(source, rules=rules), *rest])
    if (profile.get('profile_id'), profile.get('version')) == ('profile_hakuoki_edo_blossoms:windows-733340-en-combined-punctuation-actors', '2.24.0'):
        # Only the read-side speaker projection changes. Use the same native binary writer.
        wire = json.dumps(profile['sources'], ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
        require(sha256(wire).hexdigest() == '09ef2f07deb6a59d9faab8e6a3db30ebe899319dd35db97da18352034b556018')
        source, *rest = profile['sources']
        rules = [dict(r, codec=dict(r['codec'], codec_id=story.FORMAT)) for r in source['rules']]
        profile = dict(profile, profile_id=IDENTITY[0], version=IDENTITY[1], sources=[dict(source, rules=rules), *rest])
    if (profile.get('profile_id'), profile.get('version')) != IDENTITY:
        return None
    raw = profile['sources']
    wire = json.dumps(raw, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    require(not extras and sha256(wire).hexdigest() == SOURCE_PIN)
    declarations = {row['name']: row for row in raw}
    require(len(raw) == len(declarations) == 10 and declarations.keys() == PINS.keys())
    offered = plan['files']
    offered_names = {row['name'] for row in offered}
    require(0 < len(offered) == len(offered_names) == len(outputs) and offered_names <= PINS.keys()
            and offered_names == {row['name'] for row in outputs})
    for row in offered:
        name = row['name']
        if row['path'] != name or any(row[key] != value for key, value in PINS[name].items()):
            raise PatchError('source_changed')
    stock_rows = {name: dict(name=name, path=name, **info) for name, info in PINS.items()}
    # Admission only. No unselected archive is opened or synthesized by this loop.
    legacy_source = declarations[STORY] | {'rules': [{'kind': 'dialogue', 'pattern': root, 'codec': {
        'codec_id': legacy.EdoQuoteInteriors.format_id, 'version': '1.0.0', 'config': legacy.STORY_CONFIG}} for root in legacy.PATTERNS]}
    old_contract = {'profile_id': gallery.IDENTITY[0], 'version': gallery.IDENTITY[1],
                    'sources': [legacy_source, *(declarations[name] for name in gallery.GAMES)]}
    game_names = (STORY, *gallery.GAMES)
    allowed = gallery.selected(old_contract, {'files': [stock_rows[name] for name in game_names]},
                               [{'name': name} for name in game_names], ())
    for name, writer in ((STORY, story), (dictionary.STORY, dictionary)):
        scope = {'profile_id': writer.IDENTITY[0], 'version': writer.IDENTITY[1], 'sources': [declarations[name]]}
        require(writer.selected(scope, {'files': [stock_rows[name]]}, [{'name': name}], ()))
        allowed[name] = (story.package_write if name == STORY else dictionary.write, ())
    if reactions:
        from functools import partial
        allowed[STORY] = (partial(story.package_write, reactions=True), ())
    if roles:
        from functools import partial
        allowed[STORY] = (partial(story.package_write, roles=True), ())
    return {name: allowed[name] for name in sorted(offered_names)}


def write(item, original, target, destination, selection, checkpoint):
    name = item['name']
    require(name in selection and item['path'] == name)
    writer, arguments = selection[name]
    return writer(item, original, target, destination, *arguments, checkpoint)
