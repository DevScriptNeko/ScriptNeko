# SPDX-License-Identifier: GPL-3.0-only
"""Plain Entis NOA archives with multilingual XScript and standalone ERI stills."""
import re

from scriptneko.game_assets.contracts import GameAssetError

from .model import Binding, Container

ENGINE = 'Entis (NOA / XScript)'
PLUGIN_IDS = ('vn_entis_plain',)
ACCEPTS_SOURCE = True
_LANGUAGES = {'ja': 'JA', 'en': 'EN', 'zh-Hant': 'ZHTW'}
_ARCHIVE = re.compile(r'(?:script|patch[0-9]*|ending|bg|ev|title|system|ststsys)\.noa')
_UI_ARCHIVES = frozenset({'title.noa', 'system.noa', 'ststsys.noa'})
_HEADER = b'Entis\x1a\0\0\0\x04\0\x02\0\0\0\0' + b'ERISA-Archive file'.ljust(40, b'\0')


def matches(paths):
    return 'script.noa' in paths and any(p != 'script.noa' and interested(p) for p in paths)


def interested(path):
    return _ARCHIVE.fullmatch(path.casefold()) is not None


def layout_marker(key):
    return interested(key)


def source_locales(sources):
    fields = {rule.codec.config.get('language') for source in sources
              for rule in source.rules if rule.kind == 'dialogue'}
    for locale, field in _LANGUAGES.items():
        if fields == {field}:
            return (locale,)
    raise GameAssetError('lineage', 'Expected a single XScript source language')


def candidates(path, header, paths, *, source_locale=None):
    if ((source_locale or 'ja') in _LANGUAGES and interested(path)
            and header.startswith(_HEADER) and len(header) >= 84
            and header[64:72] == b'DirEntry'
            and 1 <= int.from_bytes(header[80:84], 'little') <= 32768):
        # Only the existing single-level UI transport accepts nested ERI.
        # Require a directory hint inside the bounded header. The codec
        # then validates the complete table and each child independently.
        end = 80 + int.from_bytes(header[72:80], 'little')
        if (path.casefold() in _UI_ARCHIVES and end <= len(header)
                and b'.noa\0' in header[84:end]):
            return (Container('vn_entis_plain:nested-noa', {
                'variant': 'entis-study-steady-nested-stills-v1'}),)
        return (Container('vn_entis_plain:noa', {'variant': 'entis-noa-v20400-flat-ascii-v1'}),)
    return ()


def dialogue(path, member):
    return path.casefold() not in _UI_ARCHIVES and member.casefold().endswith('.srcxml')


def member_candidate(path, member):
    return dialogue(path, member) or member.casefold().endswith('.eri')


def binding(path, member, data, names, *, source_locale=None):
    field = _LANGUAGES.get(source_locale or 'ja')
    if field and dialogue(path, member) and data.startswith(b'<?xml version="1.0" encoding="utf-8"?>'):
        return Binding('dialogue', 'vn_entis_plain:xscript', {
            'variant': 'entis-study-steady-message-attrs-v1', 'language': field})
    if (member.casefold().endswith('.eri') and data.startswith(b'Entis\x1a\0\0')
            and data[64:72] == b'Header  '):
        return Binding('image', 'vn_entis_plain:eri-lossless', {
            'variant': 'entis-eri-lossless-gamma-huffman-still-v1'})
    return None
