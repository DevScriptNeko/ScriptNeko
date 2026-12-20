"""Root Letter bounded caption plus staff-roll transport.

SPDX-License-Identifier: GPL-3.0-only
"""
from dataclasses import replace

from scriptneko.sdk import ArchiveMember, FormatError, GameAssetError
from .root_letter_assets import Binding

from .root_letter_movie_subtitles import CONFIG as SUBTITLE_CONFIG, MAX_BYTES, MOVIE_PATH_IDS, NAME, RootLetterMovieSubtitle, inspect_captions, subtitle_name
from .root_letter_staffroll import RootLetterDisplayText, RootLetterStaffRollAssets

PACKAGE = 'vn_unity_container:root-letter-caption-assets'


class RootLetterCaptionText(RootLetterDisplayText):
    def handler(self, raw):
        name_length = int.from_bytes(raw[:4], 'little')
        name = raw[4:4 + name_length]
        if NAME.fullmatch(name):
            try:
                inspect_captions(raw)
            except FormatError:
                pass
            else:
                return RootLetterMovieSubtitle(), SUBTITLE_CONFIG
        return super().handler(raw)


class RootLetterCaptionAssets(RootLetterStaffRollAssets):
    codec_id = PACKAGE
    dialogue_format = RootLetterCaptionText

    def snapshot(self, sources, config, context):
        index, native, bindings = super().snapshot(sources, config, context)
        asset_name, _ = self.native_paths(config)
        if config.get('resource', 'resources') != 'resources':
            return index, native, bindings
        members = list(index.members)
        for member in native.members:
            row = member.state
            if row.path_id not in MOVIE_PATH_IDS or row.class_id != 49:
                continue
            start = native.state.data_offset + row.relative_offset
            if row.size > MAX_BYTES:
                raise GameAssetError('bounds', 'Movie subtitle TextAsset exceeds its native byte budget')
            raw = self.archive.read(sources[asset_name], start, row.size)
            try:
                inspect_captions(raw)
            except FormatError as error:
                raise GameAssetError('variant', 'Movie subtitle layout did not qualify') from error
            key = f'movie-subtitle-{row.ordinal:06d}'
            members.append(ArchiveMember(key, f'display/{subtitle_name(raw)}--{row.path_id}.subtitle', row.size))
            bindings[key] = Binding(member.key, start, row.size, None)
        return replace(index, members=tuple(members)), native, bindings
