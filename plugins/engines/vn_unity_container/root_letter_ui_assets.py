"""Root Letter additive UI and gallery-voice displays.

SPDX-License-Identifier: GPL-3.0-only
"""
from dataclasses import replace
import re

from scriptneko.sdk import ArchiveMember, Document, FormatError, GameAssetError
from .snapshot import same

from .root_letter_assets import Binding
from .root_letter_caption_assets import RootLetterCaptionAssets, RootLetterCaptionText
from .root_letter_movie_subtitles import CONFIG as SUBTITLE, RootLetterMovieSubtitle

from .root_letter_ui_strl import CONFIG as STRL, NAME_ROWS, RootLetterUIStrl

PACKAGE = 'vn_unity_container:root-letter-ui-assets'
GALLERY_FORMAT = 'vn_unity_container:root-letter-gallery-captions'
GALLERY_NAME = re.compile(rb'gal_talk_(aya|shiori|yukari)')
GALLERY_PATHS = {2634: 'yukari', 9823: 'aya', 11440: 'shiori'}
UI_PATHS = {3453: 'strMenu', 4955: 'strSystem'}
MAX_MEMBER = 128 * 1024


def textasset_name(raw):
    return raw[4:4 + int.from_bytes(raw[:4], 'little')]


class RootLetterGalleryCaption(RootLetterMovieSubtitle):
    format_id = GALLERY_FORMAT

    def native(self, raw):
        if type(raw) is not bytes or not 12 < len(raw) <= MAX_MEMBER:
            raise FormatError('bounds', 'Invalid Root Letter gallery caption byte size')
        native_name = textasset_name(raw)
        if not GALLERY_NAME.fullmatch(native_name):
            raise FormatError('variant', 'Expected the exact Root Letter actor-interview caption')
        name_end = 4 + len(native_name)
        name_header_size = (name_end + 3) & ~3
        if any(raw[name_end:name_header_size]):
            raise FormatError('variant', 'Unexpected gallery TextAsset name alignment')
        proxy = b'\x0a\x00\x00\x00OP_MOVIE_1\0\0' + raw[name_header_size:]
        return RootLetterMovieSubtitle().parse(proxy, SUBTITLE), raw[:name_header_size]

    def parse(self, raw, config):
        self.validate_config(config)
        proxy, header = self.native(raw)
        alias = textasset_name(raw).decode('ascii').rsplit('_', 1)[1].upper()
        units = tuple(replace(unit, speaker=alias) for unit in proxy.units)
        return Document(self.format_id, raw, units, replace(proxy.state, name_header=header))

    def render(self, document, translations, config):
        self.validate_config(config)
        original = self.parse(document.raw, config)
        if not same(original, document):
            raise FormatError('snapshot', 'Root Letter gallery captions differ from their source')
        proxy, header = self.native(original.raw)
        wire = RootLetterMovieSubtitle().render(proxy, translations, SUBTITLE)
        return header + wire[len(proxy.state.name_header):]


class RootLetterUIDisplayText(RootLetterCaptionText):
    def handler(self, raw):
        name = textasset_name(raw)
        if name in NAME_ROWS:
            return RootLetterUIStrl(), STRL
        if GALLERY_NAME.fullmatch(name):
            return RootLetterGalleryCaption(), SUBTITLE
        return super().handler(raw)


class RootLetterUIAssets(RootLetterCaptionAssets):
    codec_id = PACKAGE
    dialogue_format = RootLetterUIDisplayText

    def snapshot(self, sources, config, context):
        index, native, bindings = super().snapshot(sources, config, context)
        if config.get('resource', 'resources') != 'resources':
            return index, native, bindings
        source, _ = self.native_paths(config)
        members = list(index.members)
        validator = self.dialogue_format()
        admitted = set()
        for member in native.members:
            row = member.state
            if row.path_id not in UI_PATHS.keys() | GALLERY_PATHS.keys() or row.class_id != 49:
                continue
            start = native.state.data_offset + row.relative_offset
            if row.size > MAX_MEMBER:
                raise GameAssetError('bounds', 'Root Letter display object exceeds its native limit')
            raw = self.archive.read(sources[source], start, row.size)
            stem, suffix = ((UI_PATHS[row.path_id], 'strl') if row.path_id in UI_PATHS
                            else ('gal_talk_' + GALLERY_PATHS[row.path_id], 'gallerycaption'))
            if textasset_name(raw) != stem.encode('ascii'):
                raise GameAssetError('variant', 'Root Letter display object PPtr did not match its native name')
            try:
                validator.parse(raw, {})
            except FormatError as error:
                raise GameAssetError('variant', 'Root Letter display object did not qualify') from error
            key = f'ui-display-{row.ordinal:06d}'
            members.append(ArchiveMember(key, f'display/{stem}--{row.path_id}.{suffix}', row.size))
            bindings[key] = Binding(member.key, start, row.size, None)
            admitted.add(row.path_id)
        if admitted != UI_PATHS.keys() | GALLERY_PATHS.keys():
            raise GameAssetError('variant', 'The admitted Root Letter edition must contain all pinned display objects')
        return replace(index, members=tuple(members)), native, bindings
