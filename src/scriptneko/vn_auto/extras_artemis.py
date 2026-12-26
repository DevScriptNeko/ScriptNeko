# SPDX-License-Identifier: GPL-3.0-only
"""Standalone, unencoded Artemis PF6 archives with AST 2.0 English fields."""
import re
from unicodedata import normalize

from scriptneko.game_assets.contracts import GameAssetError, member_name
from .model import Binding, Container

ENGINE = 'Artemis (plain PF6)'
PLUGIN_IDS = ('vn_artemis_pf6_plain',)
SOURCE_LOCALES = ('en',)
_MARKERS = frozenset({'iarsys64.dll', 'steamforartemis.dll', 'artemissteam_achievements64.dll'})
_ARCHIVE = re.compile(r'[^/]+\.pfs(?:\.[0-9]{3})?')
_VARIANT = 'pf6-plain-ast20-en-cn'


def matches(paths):
    # This codec exposes entry ordinals, not original names. Do not mix
    # volumes, even on apparent patch sets: their precedence is unknown.
    return not _MARKERS.isdisjoint(paths) and sum(interested(p) for p in paths) == 1


def interested(path):
    return _ARCHIVE.fullmatch(path.casefold()) is not None


def layout_marker(key):
    return key in _MARKERS or interested(key)


def candidates(path, header, paths):
    # The existing PF6 writer supports exactly two bounded directory shapes.
    if (interested(path) and len(header) >= 11 and header.startswith(b'pf6')
            and 4 <= int.from_bytes(header[3:7], 'little') <= 2**20
            and int.from_bytes(header[7:11], 'little') in (19, 2290)):
        return (Container('vn_artemis_pf6_plain:pfs', {'variant': _VARIANT}),)
    return ()


def accept_index(index):
    # The validated directory includes entries not exposed in the ordinal
    # index. Check them too, so no alternate spelling can shadow an edit.
    _, directory, _ = index.state
    paths = []
    cursor = 11
    for _ in range(int.from_bytes(directory[7:11], 'little')):
        n = int.from_bytes(directory[cursor:cursor + 4], 'little')
        paths.append(directory[cursor + 4:cursor + 4 + n])
        cursor += n + 16
    # A complete decoding is required. If both are possible, collisions in
    # either representation are grounds to reject the archive.
    checked = False
    for encoding in ('utf-8', 'cp932'):
        try:
            names = [path.decode(encoding).replace('\\', '/') for path in paths]
        except UnicodeDecodeError:
            continue
        try:
            for name in names:
                member_name(name)
        except GameAssetError:
            return False
        if len({normalize('NFC', name).casefold() for name in names}) != len(names):
            return False
        checked = True
    return checked


def dialogue(path, member):
    return member.endswith('.ast')


def member_candidate(path, member):
    return member.endswith(('.ast', '.png'))


def binding(path, member, data, names):
    if (dialogue(path, member) and data.startswith(b'astver = 2.0\r\nast = {\r\n')
            and b'en = {' in data and b'cn = {' in data):
        return Binding('dialogue', 'vn_artemis_pf6_plain:english', {'variant': _VARIANT})
    if member.endswith('.png') and data.startswith(b'\x89PNG\r\n\x1a\n'):
        return Binding('image', 'vn_artemis_pf6_plain:png', {'format': 'png'})
    return None
