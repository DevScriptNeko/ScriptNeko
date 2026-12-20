"""Root Letter source-proven guide and music titles.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256

from scriptneko.sdk import ArchiveMember, Document, FormatError, GameAssetError, Unit
from .root_letter_assets import Binding
from .root_letter_dialogue import FOOTER, MARKER, MAX_STRING, QWORD, unpack_textasset
from .root_letter_ui_assets import textasset_name
from .root_letter_ui_strl import NativeUI
from .root_letter_area_chara import RootLetterAreaChara, RootLetterAreaCharaAssets, RootLetterAreaCharaDispatch, plain

FORMAT = 'vn_unity_container:root-letter-gallery-titles'
PACKAGE = 'vn_unity_container:root-letter-gallery-titles-assets'
CONFIG = {'variant': 'root-letter-en-gallery-guide-bgm-v1'}
NAME = b'dbGallery'
PATH = 3282
METADATA_PIN = '8c3a9d1830e1f4d41305fe522d7d387c035938e533bf3266d1ce04b575db8875'
EMPTY_SLOT = 0xffffffff


def fail(message):
    raise FormatError('variant', message)


class RootLetterGalleryTitles(RootLetterAreaChara):
    format_id = FORMAT

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('Select the exact Root Letter guide and music display table')

    def parse(self, raw, config):
        self.validate_config(config)
        prefix, body = unpack_textasset(raw)
        end = len(body) - FOOTER.size
        footer = FOOTER.unpack_from(body, end)
        if (textasset_name(raw) != NAME or footer[:8] != MARKER
                or footer[8:14] != (0, 1, 6144, 6144, 768, 18432)
                or not 18432 < end or not 165 <= footer[14] <= 8192 or footer[15:] != (1, 0, 0, 0, 0)
                or sha256(body[6144:18432]).hexdigest() != METADATA_PIN):
            fail('Native Root Letter gallery menu layout did not qualify')
        start = cursor = 18432
        strings = {}
        for _ in range(footer[14]):
            terminator = body.find(b'\0', cursor, min(end, cursor + MAX_STRING))
            if terminator < cursor:
                fail('Gallery title table contains an unbounded string')
            try:
                strings[cursor-start] = body[cursor:terminator].decode('utf8', 'strict')
            except UnicodeError as error:
                raise FormatError('encoding', 'Invalid UTF-8 in native gallery titles') from error
            cursor = terminator + 1
        if not 0 <= end-cursor < 16 or any(body[cursor:end]):
            fail('Unexpected gallery menu alignment')
        units, fields = [], []
        for name, base, stride, used in (('guide',0,144,26), ('music',4608,16,19)):
            for index in range(32):
                at = base + index * stride
                ref, = QWORD.unpack_from(body, at)
                if index >= used:
                    if ref != EMPTY_SLOT:
                        fail('Unexpected populated gallery list slot')
                    continue
                text = strings.get(ref)
                if not plain(text) or '#' in text:
                    fail('Unexpected native guide or track title')
                key = f'{name}-{index + 1:02d}'
                units.append(Unit(key,text,order=len(units)))
                fields.append((key,at,()))
        state = NativeUI(prefix, body, footer, start, cursor, tuple(strings.items()), tuple(fields))
        return Document(FORMAT,raw,tuple(units),state)


class RootLetterGalleryTitlesDispatch(RootLetterAreaCharaDispatch):
    def handler(self, raw):
        if textasset_name(raw) == NAME:
            return RootLetterGalleryTitles(), CONFIG
        return super().handler(raw)


class RootLetterGalleryTitlesAssets(RootLetterAreaCharaAssets):
    codec_id = PACKAGE
    dialogue_format = RootLetterGalleryTitlesDispatch

    def snapshot(self, sources, config, context):
        index, native, bindings = super().snapshot(sources, config, context)
        if config.get('resource', 'resources') != 'resources':
            return index, native, bindings
        source, _ = self.native_paths(config)
        matches = tuple(m for m in native.members if m.state.path_id == PATH and m.state.class_id == 49)
        if len(matches) != 1:
            raise GameAssetError('variant', 'The pinned Root Letter edition must include its exact gallery menu')
        member, = matches
        start = native.state.data_offset + member.state.relative_offset
        if member.size > 128 * 1024:
            raise GameAssetError('bounds', 'Gallery menu exceeds its native byte budget')
        try:
            RootLetterGalleryTitles().parse(self.archive.read(sources[source],start,member.size), CONFIG)
        except FormatError as error:
            raise GameAssetError('variant', 'Gallery menu TextAsset did not qualify') from error
        key = f'gallery-titles-{member.state.ordinal:06d}'
        mounted = ArchiveMember(key,'display/dbGallery--3282.gallerytitles',member.size)
        bindings[key] = Binding(member.key,start,member.size,None)
        return replace(index, members=(*index.members,mounted)), native, bindings
