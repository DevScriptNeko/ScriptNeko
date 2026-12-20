# SPDX-License-Identifier: GPL-3.0-only
"""Explicit-only Spanish UI source spans in the stock multilingual XML."""
from dataclasses import replace

from scriptneko.sdk import ArchiveIndex, FormatError, GameAssetError

from .freeze import mapping
from .love_money_ui_archive import LoveMoneyUIArchive
from .love_money_ui_text import MAX_FIELDS, parse, render_native
from .snapshot import same


FORMAT = 'vn_unity_container:love-money-ui-es'
ARCHIVE = 'vn_unity_container:love-money-ui-es-archive'
VARIANT = 'love-money-ui-translation-xml-es-v1'
SUPPORTED = 'es'


def document(raw, *, locale=SUPPORTED, identity=FORMAT):
    return replace(parse(raw, source_locale=locale, use_default=False), format_id=identity)


def canonical(original, edited, *, locale=SUPPORTED, identity=FORMAT):
    a, b = document(original, locale=locale, identity=identity), document(edited, locale=locale, identity=identity)
    if [u.key for u in a.units] != [u.key for u in b.units]:
        raise FormatError('identity', 'Spanish native UI keys changed')
    edits = {y.key: y.source for x, y in zip(a.units, b.units, strict=True) if x.source != y.source}
    if render_native(a, edits, source_locale=locale, use_default=False) != edited:
        raise FormatError('identity', 'Native UI edit changed bytes outside explicit Spanish spans')


class LoveMoneySpanishUI:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'
    locale = SUPPORTED
    variant = VARIANT

    def validate_config(self, config):
        if dict(config) != {'variant': self.variant}:
            raise FormatError('config', 'Select the exact explicit Spanish UI variant')

    def parse(self, raw, config):
        self.validate_config(config)
        return document(raw, locale=self.locale, identity=self.format_id)

    def render(self, snapshot, translations, config):
        self.validate_config(config)
        original = self.parse(snapshot.raw, config)
        if not same(snapshot, original):
            raise FormatError('snapshot', 'Native Spanish UI snapshot changed')
        return render_native(original, mapping(translations, MAX_FIELDS), source_locale=self.locale, use_default=False)


class LoveMoneySpanishUIArchive(LoveMoneyUIArchive):
    codec_id = ARCHIVE
    variant = VARIANT
    replacement_guard = staticmethod(canonical)
    format_id = FORMAT
    locale = SUPPORTED
    document_count = 24

    def _open(self, original):
        archive, native, data, outer = super()._open(original)
        index = archive.state.inner_index
        use = []
        for member in archive.members:
            inner = index.member(member.key)
            raw = self.inner.read(native, index.state.data_offset + inner.state.relative_offset, inner.size)
            try:
                projected = document(raw, locale=self.locale, identity=self.format_id)
            except FormatError as exc:
                raise GameAssetError('variant', 'Refused native Spanish UI TextAsset', member.name) from exc
            if projected.units:
                use.append(member)
        if len(use) != self.document_count:
            raise GameAssetError('variant', 'Native UI document count differs for the selected locale')
        return ArchiveIndex(self.codec_id, tuple(use), archive.state), native, data, outer
