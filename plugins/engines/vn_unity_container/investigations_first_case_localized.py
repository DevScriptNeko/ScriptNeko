# SPDX-License-Identifier: GPL-3.0-only
"""One native catalogue package for English Collection story, images and UI."""
from scriptneko.sdk import Document, FormatError, GameAssetError

from .freeze import configuration
from .investigations_compact import HEADER, compress, decompress
from .investigations_compact_text import Snapshot
from .investigations_first_case import InvestigationsFirstCase
from .investigations_graphics_package import CATALOG
from .snapshot import same

from .investigations_localization_bundles import FONT_TABLE, LocalizationBundle, facts
from .investigations_localization_strings import CONFIG as TEXT, MAX_BYTES, StringTableText


PACKAGE = 'vn_unity_container:investigations-first-case-english-localized-assets'
VARIANT = 'investigations-unity2022-english-first-case-image-ui-catalog-v1'
FORMAT = 'vn_unity_container:investigations-compact-localization-text'
FORMAT_VARIANT = 'investigations-compact-english-localization-v1'
CONFIG = {'variant': VARIANT}
FORMAT_CONFIG = {'variant': FORMAT_VARIANT}


class CompactStringTableText:
    api_version, version = 1, '1.0.0'
    format_id = FORMAT

    def __init__(self):
        self.inner = StringTableText()

    @staticmethod
    def validate_config(config):
        try:
            admitted = dict(configuration(config)) == FORMAT_CONFIG
        except ValueError as error:
            raise FormatError('config', 'Invalid compact StringTable configuration') from error
        if not admitted:
            raise FormatError('config', 'Select exact English compact StringTable variant')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not HEADER < len(raw) <= MAX_BYTES + 4096:
            raise FormatError('limit', 'Compact StringTable exceeds its native budget')
        if int.from_bytes(raw[8:16], 'little') > MAX_BYTES:
            raise FormatError('limit', 'Compact StringTable exceeds its native decompression budget')
        try:
            body = decompress(raw)
        except GameAssetError as error:
            raise FormatError(error.code, str(error)) from error
        original = self.inner.parse(body, TEXT)
        return Document(self.format_id, raw, original.units, Snapshot(original))

    def render(self, document, translations, config):
        if type(document) is not Document or document.format_id != self.format_id:
            raise FormatError('snapshot', 'Expected original compact StringTable')
        baseline = self.parse(document.raw, config)
        if not same(document, baseline):
            raise FormatError('snapshot', 'Compact StringTable snapshot changed')
        original = baseline.state.document
        rendered = self.inner.render(original, translations, TEXT)
        if not same(document, baseline):
            raise FormatError('snapshot', 'Compact StringTable changed during replacement')
        return baseline.raw if rendered == original.raw else compress(rendered)


class InvestigationsFirstCaseLocalized(InvestigationsFirstCase):
    codec_id = PACKAGE

    def __init__(self, cancellation=None):
        super().__init__(cancellation)
        scope = facts()
        readonly = dict(self.readonly)
        for name, digest in scope['readonly'].items():
            if name in readonly and readonly[name] != digest:
                raise GameAssetError('config', 'Shared native package source witnesses disagree')
            readonly[name] = digest
        additional = tuple({'kind': 'bundle', 'name': group['name'], 'files': group['files'],
                            'images': len(group['tables']) - int(FONT_TABLE in group['tables'])}
                           for group in scope['groups'])
        children = tuple(LocalizationBundle(group['tables'], cancellation) for group in scope['groups'])
        self.groups += additional
        self.children += children
        self.readonly = tuple(sorted(readonly.items()))
        self.required = frozenset(group['name'] for group in self.groups) | frozenset(readonly) | {CATALOG}
        self.catalog_names += tuple(group['name'].rsplit('/', 1)[-1] for group in additional)
        self.expected_files = len(self.required)
        self.expected_groups = len(self.groups)
        if self.expected_files != 89 or self.expected_groups != 82 or len(set(self.catalog_names)) != 81:
            raise GameAssetError('config', 'Exact combined English native source closure changed')

    @staticmethod
    def validate_config(config):
        if dict(configuration(config)) != CONFIG:
            raise GameAssetError('config', 'Select exact English story, image and localization package')
