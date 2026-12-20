# SPDX-License-Identifier: GPL-3.0-only
"""Use existing stock-only block commands for the exact optional Narcissu recipe."""

from pathlib import PurePosixPath
from struct import unpack

from .delta import BLOCK
from .delta_shifted_xor import encode, exact
from .reader import require


VERSION = '1.2.0'
PROFILES = {f'profile_narcissu_voices_{locale}:windows-steam-native-exact-himeko-v3':(VERSION,locale)
            for locale in ('en','ja')}
PROFILES.update({f'profile_narcissu_voices_{locale}:windows-steam-native-exact-bilingual-actor-cues-v4':('1.3.0',locale)
                 for locale in ('en','ja')})
PROFILES.update({f'profile_narcissu_voices_{locale}:windows-steam-native-exact-authored-narrator-cues-v5':('1.5.0',locale)
                 for locale in ('en','ja')})
CARRIERS = {
    '0.utf': (2399387,'7e12c74957075820757fc5f1d33ad8f9d99da11762c408c13a10f33d63f48865'),
    'arc.nsa': (233316255,'95e645fbcf4bef72ec72e3ac5006529162040c0d65ea2499902419ca4648381e'),
    'arc1.nsa': (16998308,'00ea5067e04f6b5870058e973dd8aeefd9de4af204e15c25d5b756986c623ea4'),
}
SOURCES = CARRIERS | {
    'cursor0.bmp': (12342,'c63b473924800933a40c3c1aa7d4a7e056bb34764b1821cb5d0ac04404bcc4c3'),
    'narci2.exe': (8717203,'eaa81b8338bda74678c45141e8634ed17299e168f7c1c2825669fb3ce9b6df62'),
}


def selected(profile):
    recipe = PROFILES.get(profile.get('profile_id'))
    if recipe is None:
        return False
    version, locale = recipe
    require(profile.get('version')==version and tuple(profile.get('source_locales',()))==(locale,), 'invalid_outputs')
    return True


def validate_manifest_inputs(profile, plan, extras):
    if not selected(profile):
        return
    seen = set()
    for item in plan['files']:
        path = item['path']
        require(path==item['name'] and path in SOURCES and path not in seen, 'invalid_outputs')
        seen.add(path)
        require((item['size'],item['sha256'])==SOURCES[path], 'source_changed')
    require(set(SOURCES)==seen, 'invalid_outputs')
    for row in extras or ():
        normalized = PurePosixPath(row['path'].replace('\\','/').casefold())
        require(str(normalized) not in seen and not any(str(parent) in seen for parent in normalized.parents),
                'invalid_outputs')


def applies(profile, item):
    return selected(profile) and item['name']==item['path'] and item['name'] in CARRIERS


def script_extents(original, target, before, after):
    require(BLOCK<=before<=4*1024**2 and BLOCK<=after<=4*1024**2, 'invalid_outputs')
    a,b = exact(original,0,before),exact(target,0,after)
    prefix=0
    for pair in zip(a,b):
        if pair[0]!=pair[1]:
            break
        prefix+=1
    suffix=0
    limit=min(before,after)-prefix
    while suffix<limit and a[before-suffix-1]==b[after-suffix-1]:
        suffix+=1
    result=[]
    if prefix:
        result.append((0,0,prefix))
    if suffix:
        result.append((before-suffix,after-suffix,suffix))
    return result


def archive_extents(original, target, before, after):
    require(BLOCK<=before<=after<=before+32*1024**2, 'invalid_outputs')
    count,body = unpack('>HI',exact(original,0,6))
    require(0<count<=16384 and 6<body<1024**2, 'invalid_outputs')
    require(exact(target,0,6)==exact(original,0,6), 'output_changed')
    # The SDK append writer keeps the stock archive body and directory order.
    # Its directory and appended bytes are encoded only as stock XOR residuals.
    return [(body,body,before-body)]


def write(item, original, target, destination, checkpoint):
    name = item['name']
    before,after = item['original']['size'],item['output']['size']
    require((before,item['original']['sha256'])==CARRIERS[name], 'source_changed')
    profile = script_extents if name=='0.utf' else archive_extents
    result = encode(original,target,destination,before,after,profile(original,target,before,after),checkpoint)
    require(result['original_sha256']==CARRIERS[name][1] and result['output_sha256']==item['output']['sha256'],
            'output_changed')
    return result
