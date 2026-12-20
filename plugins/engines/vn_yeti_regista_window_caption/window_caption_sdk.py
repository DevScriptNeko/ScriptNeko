# SPDX-License-Identifier: GPL-3.0-only
"""Root Double local PE resource support for the caption and seven icons."""
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO

from plugins.vn_cri_iwaihime import cpk
from plugins.vn_nknoevl_extra.pe_resources import PEPictureArchive, VARIANT as ICONS
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit

from . import window_caption as caption


PROVIDER = 'vn_yeti_regista_window_caption'
FORMAT = f'{PROVIDER}:window-caption'
ARCHIVE = f'{PROVIDER}:window-caption-and-icons'
VERSION = '1.0.0'
CONFIG = {'variant': 'root-double-1035581-window-caption-v1'}
MEMBER = 'strings-07'
MEMBER_NAME = 'STRING/7/1041'
UNIT_KEY = 'window-caption'
ICON_CONFIG = {'variant': ICONS}


class CaptionText:
    api_version, version, format_id = 1, VERSION, FORMAT

    def validate_config(self, value):
        if value != CONFIG:
            raise FormatError('config', 'Select exact Root Double Windows Steam build 1035581')

    def parse(self, raw, value):
        self.validate_config(value)
        values = caption.decode(raw)
        return Document(FORMAT, raw, (Unit(UNIT_KEY, values[caption.WINDOW_TITLE]),), sha256(raw).digest())

    def render(self, document, translations, value):
        if type(document) is not Document or not isinstance(translations, Mapping):
            raise FormatError('snapshot', 'Expected the original Windows caption and a translation map')
        fresh = self.parse(document.raw, value)
        if fresh != document or fresh.state != document.state or translations.keys() - {UNIT_KEY}:
            raise FormatError('snapshot', 'The original Windows caption or translation key changed')
        if UNIT_KEY not in translations:
            return document.raw
        return caption.encode(document.raw, translations[UNIT_KEY])


class CaptionAndIcons:
    api_version, version, codec_id, can_write = 1, VERSION, ARCHIVE, True

    def validate_config(self, value):
        if value != CONFIG:
            raise GameAssetError('config', 'Select exact Root Double Windows Steam build 1035581')

    def inspect(self, source, value):
        self.validate_config(value)
        if cpk.size(source) != caption.SIZE:
            raise GameAssetError('size', 'Unexpected Root Double Windows executable size')
        raw = cpk.read(source, 0, caption.SIZE)
        icons = PEPictureArchive().inspect(BytesIO(raw), ICON_CONFIG)
        try:
            title_table = caption.verify_resource_container(raw, icons.state)
        except FormatError as error:
            raise GameAssetError('resource', str(error)) from error
        members = (*icons.members, ArchiveMember(MEMBER, MEMBER_NAME, len(title_table)))
        return ArchiveIndex(ARCHIVE, members, icons)

    def snapshot(self, source, index, config):
        fresh = self.inspect(source, config)
        if type(index) is not ArchiveIndex or index != fresh or index.state != fresh.state \
                or index.state.state != fresh.state.state:
            raise GameAssetError('snapshot', 'The indexed Root Double launcher changed')
        return cpk.read(source, 0, caption.SIZE)

    def read_member(self, source, index, key, output, config):
        data = self.snapshot(source, index, config)
        if key == MEMBER:
            cpk.write(output, caption.native_table(data))
        else:
            PEPictureArchive().read_member(BytesIO(data), index.state, key, output, ICON_CONFIG)

    def rebuild(self, source, index, replacements, output, config):
        original = self.snapshot(source, index, config)
        if sha256(original).hexdigest() != caption.PIN:
            raise GameAssetError('stock', 'Expected the exact original Windows executable for rebuilding')
        if not isinstance(replacements, Mapping) or replacements.keys() - {member.key for member in index.members}:
            raise GameAssetError('member', 'Unknown Root Double resource member')
        if not replacements:
            cpk.write(output, original)
            return
        initial = original[caption.TABLE:caption.TABLE + caption.LIMIT]
        title = caption.decode(initial)[caption.WINDOW_TITLE]
        try:
            if MEMBER in replacements:
                stream = replacements[MEMBER]
                size = cpk.size(stream)
                if not 0 < size <= caption.LIMIT:
                    raise FormatError('size', 'The Windows string table exceeded its original resource slot')
                replaced = cpk.read(stream, 0, size)
                title = caption.decode(replaced)[caption.WINDOW_TITLE]
                if caption.encode(initial, title) != replaced:
                    raise FormatError('resource', 'Only the Windows caption may change')
            icon_updates = {key: value for key, value in replacements.items() if key != MEMBER}
            icons = BytesIO()
            PEPictureArchive().rebuild(BytesIO(original), index.state, icon_updates, icons, ICON_CONFIG)
            result, _ = caption.fill(original, icons.getvalue(), title)
        except FormatError as error:
            raise GameAssetError('resource', str(error)) from error
        cpk.write(output, result)
