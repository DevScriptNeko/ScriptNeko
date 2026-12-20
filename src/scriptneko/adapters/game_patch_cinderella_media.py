# SPDX-License-Identifier: GPL-3.0-only
"""Exact target path and edition pins for Cinderella prepared media."""
from scriptneko.game_assets.contracts import GameAssetError
from .game_patch_cinderella_webm import MAX_MOVIE_BYTES

ARCHIVE = 'game/archive.rpa'
ARCHIVE_SIZE = 1_202_182_170
ARCHIVE_SHA256 = '603ea2f86b692d02884acc21eb459739e5a6da8c159db217a8dc06092ff89ff2'
MOVIE = 'game/vid.webm'
MEMBER = 'vid.webm'
MOVIE_SIZE = 180_589_502
MODULES = ('renpy/config','renpy/main','renpy/loader','renpy/audio/audio','renpy/display/video','renpy/exports')
GUARDS = {name+ext for name in MODULES for ext in ('.py','.pyo')} | {'CinderellaPhenomenon.py','CinderellaPhenomenon.exe'}
ENTRY = 'vn_renpy_container:rpa3-py2'
ARCHIVE_CONFIG = {'variant':'rpa-3.0-python2-single-segment-v1'}
GUARD_PINS = {
    'CinderellaPhenomenon.exe': 'c02fd93f6a9ad7127d030c77d1528aaca120163b44d6e9fbabcc81222019b2dc',
    'CinderellaPhenomenon.py': '1ab5ac37ef8f16dcfcb8e66b43421494420f7179abba39ac3953404edde2e8d8',
    'renpy/audio/audio.py': 'aeebea290271cf01e8954afb7d0ed74ce065a530c2f27e57c2a983e3c91a7f60',
    'renpy/audio/audio.pyo': '107fc9b68c43d4e01a588d6e3088eb746cebfa19e38a44dfd36823c5c76b0e25',
    'renpy/config.py': '7e24c3ca49f270be334d984167c8fcc0b08866ad46b95bef1894cc888b5113d7',
    'renpy/config.pyo': '83f27563b3a16af88b768dc450fc41293dd50b33004e308faecb077cb92d55d6',
    'renpy/display/video.py': '81725a07f807e4b37c6c5f06382d353367530e509255e6b4efb0d3592c6f0b95',
    'renpy/display/video.pyo': '3cc7ff05c3e764446c679ca9a7c645b49e0c65ecdcdcfa6b7ccc2494636c13de',
    'renpy/exports.py': '7e36cd2a0e33042ecd5d11c8c6dc4027659d26f05111bff48e0a46d52eca7217',
    'renpy/exports.pyo': '9ff480406b75f00ec4deceb3a447c5263186060b8768b5ef86338bcb43cc4391',
    'renpy/loader.py': '42ef90fca098a454f14d3a0b5773e85e438bfe58d42693ab864c10ea08a6a05e',
    'renpy/loader.pyo': 'f9acf01498d5d465196c7e6edcdded35d4b0321af07bfe4a44f8f8472de03a93',
    'renpy/main.py': '4f3db47d3f58e13c1c843b77d57ff5c4331543f3f6585a6cce7ea31798dfe04f',
    'renpy/main.pyo': '8592080f10ba1d2f87697ff59998d0cda938c528c6919137852f30668ab7ff7a',
}


def match_carrier(plan):
    return next((row for row in plan['files'] if row['name'] == ARCHIVE
                 and row['path'] == ARCHIVE and row['sha256'] == ARCHIVE_SHA256
                 and row['size'] == ARCHIVE_SIZE), None)


def match_loader(plan):
    return {(row['name'],row['path']):row['sha256'] for row in plan['files']
            if row['name'] in GUARDS} == {(name,name):pin for name,pin in GUARD_PINS.items()}


def may_shadow_movie(path):
    parts = path.casefold().split('/')
    return len(parts) >= 2 and parts[0] == 'game' and parts[-1] == 'vid.webm'


def cinderella_movie_upload(plan, extras):
    if match_carrier(plan) is None:
        return None
    candidates = [row for row in extras if may_shadow_movie(row['path'])]
    if not candidates:
        return None
    if len(candidates) != 1 or candidates[0]['path'] != MOVIE:
        raise GameAssetError('conflict','The Cinderella opening must use the exact game/vid.webm destination')
    if not match_loader(plan):
        raise GameAssetError('lineage','The Cinderella opening requires the exact Windows loader-bound recipe')
    candidate, = candidates
    if not 0 < candidate['size'] <= MAX_MOVIE_BYTES:
        raise GameAssetError('limit','The prepared Cinderella opening exceeds its supported size')
    return candidate


