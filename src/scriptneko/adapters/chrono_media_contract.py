# SPDX-License-Identifier: GPL-3.0-only
"""Edition and slot contract for Chrono Jotter's three prepared videos."""

from scriptneko.sdk import GameAssetError


PROFILE = ('profile_chrono_jotter_speakers:local-exact-kag-and-prepared-wmv3', '1.2.0')
COMBINED_PROFILE = ('profile_chrono_jotter_speakers:local-exact-kag-interface-and-prepared-wmv3', '1.4.0')
CAPTURE = ('Data.xp3', 1_887_121_650, 'bd416a5fd48c97a4f0920356bdeb6a8fb2948470b9e04609ad0955f14be4731b')
ALL_MOVIES_PROFILE = ('profile_chrono_jotter_speakers:local-exact-full-stills-and-six-prepared-wmv3', '1.5.0')
ROLE_PROFILE = ('profile_chrono_jotter_speakers:local-exact-foreground-source-roles-v6', '1.6.0')
ADDITIONAL_ROLE_PROFILE = ('profile_chrono_jotter_speakers:local-exact-foreground-and-literal-quake-v61', '1.6.1')
LITERAL_ROLE_PROFILE = ('profile_chrono_jotter_speakers:local-exact-literal-sound-and-flag-speakers', '1.6.2')
PAGE_ROLE_PROFILE = ('profile_chrono_jotter_speakers:local-exact-continuing-page-speakers', '1.6.3')
CUMULATIVE_PAGE_ROLE_PROFILE = ('profile_chrono_jotter_speakers:local-exact-cumulative-page-and-printed-speakers', '1.6.4')
NONFILM_UI_PROFILE = ('profile_chrono_jotter_speakers:local-exact-nonfilm-roles-and-ui-captions', '1.6.8')
ALL_MOVIE_PROFILES = (ALL_MOVIES_PROFILE, ROLE_PROFILE, ADDITIONAL_ROLE_PROFILE, LITERAL_ROLE_PROFILE, PAGE_ROLE_PROFILE, CUMULATIVE_PAGE_ROLE_PROFILE, NONFILM_UI_PROFILE)
PREFIX = 'scriptneko-chrono-jotter'
SLOTS = {
    f'{PREFIX}/dream1.wmv': ('video/dream1.wmv', '1d11a1e98db267f05dd18624eaf6cefa7172b9bdd9a4be82fa2d33cf24e09af4',
                            41_728_120, (298, 447), (1280, 720)),
    f'{PREFIX}/staff.wmv': ('video/staff.wmv', '2ae7bb2a0f12308554fd42cea3324dbc5af0611dbb4c6a5dddb7c504d3e8d44e',
                           64_425_913, (250, 375), (1920, 1080)),
    f'{PREFIX}/untitled.wmv': ('video/Untitled.wmv', '62e8c059716a1495554591764b194c7d51d6c127d2470969541fee5f2a158bd4',
                              91_957_788, (0, 125), (1920, 1080)),
}

BODY_SLOTS = {'scriptneko-chrono-jotter/body1.wmv': ('video/body1.wmv', '82ef4de61d881cee26c2b4bc35e94a98c2704a574742a91ebafec0e9858a1db9', 6843405, (0, 66), (1280, 720)), 'scriptneko-chrono-jotter/body2.wmv': ('video/body2.wmv', '7d3fa380b2321a58a02ca8bc6b2d098b59fae1b2fb02d64bab49c5553c57b02f', 7029197, (0, 66), (1280, 720)), 'scriptneko-chrono-jotter/body3.wmv': ('video/body3.wmv', '3af9931d469a55d7e6a8b4dc4fc986e5b0ced17e46ad18c526160cc56e794e7e', 6957568, (125, 250), (1280, 720))}
SLOTS.update(BODY_SLOTS)


def require(valid, message, code='invalid'):
    if not valid:
        raise GameAssetError(code, message)


def selections(plan, uploads, identify):
    rows = [row for row in uploads if row['path'].split('/', 1)[0].casefold() == PREFIX]
    if not rows:
        return {}
    identity = tuple(identify())
    require(identity in (PROFILE, COMBINED_PROFILE, *ALL_MOVIE_PROFILES), 'Prepared Chrono movies require the exact optional recipe', 'lineage')
    require(identity in ALL_MOVIE_PROFILES or all(row['path'] not in BODY_SLOTS for row in rows),
            'These prepared Chrono films require the exact six-film recipe', 'lineage')
    captures = [row for row in plan['files'] if row['name'] == row['path'] == CAPTURE[0]]
    require(len(captures) == 1 and tuple(captures[0][key] for key in ('path', 'size', 'sha256')) == CAPTURE,
            'Prepared Chrono movies require the pinned unprotected Data.xp3', 'lineage')
    require(all(row['path'] in SLOTS for row in rows) and len(rows) == len({row['path'] for row in rows}),
            'Use a unique, supported Chrono prepared movie path')
    require(all(type(row['size']) is int and 0 < row['size'] <= SLOTS[row['path']][2] + 8 * 1024**2
                for row in rows), 'A prepared Chrono movie exceeds its native extent budget', 'limit')
    return {SLOTS[row['path']][0]: row for row in rows}
