# SPDX-License-Identifier: GPL-3.0-only
"""Project seven explicit self-identifications from the Steam English books."""

from dataclasses import replace
from hashlib import sha256

from scriptneko.sdk import Document, FormatError

from .freeze import configuration, mapping
from .snapshot import same
from .tina_complete_book import TinaCompleteBook, VARIANT as NATIVE_VARIANT


FORMAT = 'vn_unity_container:tina-authored-names'
VARIANT = 'tina-en-seven-native-self-identifications-v1'
NATIVE = TinaCompleteBook()
NATIVE_CONFIG = {'variant': NATIVE_VARIANT}
BOOKS = {
    'class-114/path-n6161756399970564215.object': (
        '68e88cc7d2cc4abf2f47cbd65f72022663f44a8db4ef26654d24f9f1ed60dd9c',
        {'grid-0000-row-000200': ('kanna', 'Kanna')},
    ),
    'class-114/path-p484118641085959157.object': (
        '942350ff7f1d7a75c13304b3c5b7da234e48f5d4d0c877226affc49a9b3f8f82',
        {'grid-0000-row-000237': ('kanna', 'Kanna')},
    ),
    'class-114/path-n1199370003139238362.object': (
        '898fd8c70edb60f57f15df0d502771050e34b938a6abf8d5bb57f1c52303678a',
        {
            'grid-0001-row-000116': ('emi', 'Emi'),
            'grid-0003-row-000056': ('emi', 'Emi'),
            'grid-0004-row-000160': ('emi', 'Emi'),
            'grid-0004-row-000186': ('jin', 'Jing Xiaoran'),
        },
    ),
    'class-114/path-n3181037606416472069.object': (
        '1b683c16d5a20251e2346ab82d13b3205592c3b6c9279ec33b5f4fddd6c34837',
        {'grid-0003-row-000437': ('mob', 'Satou')},
    ),
}


class TinaAuthoredNames:
    api_version = 1
    version = '1.0.0'
    format_id = FORMAT

    @staticmethod
    def validate_config(config):
        try:
            selected = configuration(config)
        except ValueError as error:
            raise FormatError('config', 'Invalid authored Tina book configuration') from error
        if (set(selected) != {'variant', 'member'} or selected['variant'] != VARIANT
                or type(selected['member']) is not str or selected['member'] not in BOOKS):
            raise FormatError('config', 'Select one of the four reviewed English Tina books')

    def _project(self, raw, config):
        self.validate_config(config)
        digest, witnesses = BOOKS[config['member']]
        native = NATIVE.parse(raw, NATIVE_CONFIG)
        selected, neutral_texts = [], {}
        for unit in native.units:
            if unit.key in witnesses:
                voice, display_name = witnesses[unit.key]
                if unit.speaker != voice:
                    raise FormatError('edition', 'The original Tina voice group differs')
                neutral_texts[unit.key] = 'Q' + '\\n' * unit.source.count('\\n')
                selected.append(replace(unit, speaker=display_name, order=len(selected)))
        if neutral_texts.keys() != witnesses.keys():
            raise FormatError('edition', 'One or more reviewed Tina dialogue rows are missing')
        normalized = NATIVE.render(native, neutral_texts, NATIVE_CONFIG)
        if sha256(normalized).hexdigest() != digest:
            raise FormatError('edition', 'Native Tina book bytes outside the reviewed dialogue differ')
        return native, Document(self.format_id, raw, tuple(selected), native.state)

    def parse(self, raw, config):
        return self._project(raw, config)[1]

    def render(self, document, translations, config):
        if type(document) is not Document:
            raise FormatError('snapshot', 'Expected a captured authored Tina book')
        native, captured = self._project(document.raw, config)
        if not same(document, captured):
            raise FormatError('snapshot', 'The authored Tina book snapshot changed')
        try:
            changes = mapping(translations, len(captured.units))
        except ValueError as error:
            raise FormatError('mapping', 'Invalid authored Tina replacement mapping') from error
        if changes.keys() - {unit.key for unit in captured.units}:
            raise FormatError('key', 'Only reviewed Tina dialogue rows can be changed')
        result = NATIVE.render(native, changes, NATIVE_CONFIG)
        fresh = self.parse(result, config)
        if fresh.units != tuple(replace(unit, source=changes.get(unit.key, unit.source)) for unit in captured.units):
            raise FormatError('verify', 'Edited Tina rows differ after reopening')
        return result
