# SPDX-License-Identifier: GPL-3.0-only
"""Nine RGB-only DIB slots in one exact unsigned Hou+ x64 launcher."""

from collections.abc import Mapping
from hashlib import sha256

from plugins.vn_nknoevl_extra.pe_dib import PEIconCursorDIB
from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError


OWNER = 'vn_higurashi_hou_plus_shell'
ARCHIVE = f'{OWNER}:icons-archive'
IMAGE = f'{OWNER}:icon-dib'
VARIANT = 'hou-plus-2491040-unsigned-x64-launcher-icons-v1'
FILE = 'HigurashiEp10.exe'
SIZE = 650_752
STOCK = 'ecccc7721046cba94d763156a2c96f8f703500b8b01c1b07d5dd9611ee7468d6'
IMMUTABLE = '054e0190d145bd7ec9cced20bf88e96766f10da63c3875662641dea76496a2f8'
# Stock RT_ICON ids 1 through 9, language 1033: width, file offset, DIB size.
SLOTS = (
    (256, 83_632, 270_376),
    (192, 354_008, 152_104),
    (128, 506_112, 67_624),
    (96, 573_736, 38_056),
    (64, 611_792, 16_936),
    (48, 628_728, 9_640),
    (32, 638_368, 4_264),
    (24, 642_632, 2_440),
    (16, 645_072, 1_128),
)
MEMBERS = tuple(ArchiveMember(f'icon-{index}', f'ICON/{index}/1033', size)
                for index, (_, _, size) in enumerate(SLOTS, 1))
BY_KEY = {member.key: slot for member, slot in zip(MEMBERS, SLOTS, strict=True)}


def stock_boundary(raw):
    if type(raw) is not bytes or len(raw) != SIZE:
        raise GameAssetError('edition', 'Use the exact unsigned Hou+ x64 launcher.')
    protected = bytearray(raw)
    for width, start, _ in SLOTS:
        first = start + 40
        end = first + width * width * 4
        blank = bytes(width * width)
        for channel in range(3):
            protected[first + channel:end:4] = blank
    if sha256(protected).hexdigest() != IMMUTABLE:
        raise GameAssetError('edition', 'Hou+ launcher bytes differ outside the nine icon RGB slots.')


class HouPlusIcon(PEIconCursorDIB):
    codec_id = IMAGE


class HouPlusShell:
    api_version, version, codec_id, can_write = 1, '1.0.0', ARCHIVE, True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            raise GameAssetError('config', 'Choose the exact unsigned Hou+ x64 launcher recipe.')

    def source(self, stream, config):
        self.validate_config(config)
        previous = stream.tell()
        try:
            stream.seek(0)
            raw = stream.read(SIZE + 1)
        finally:
            stream.seek(previous)
        stock_boundary(raw)
        return raw

    def inspect(self, source, config):
        raw = self.source(source, config)
        return ArchiveIndex(ARCHIVE, MEMBERS, sha256(raw).digest())

    def captured(self, source, index, config):
        raw = self.source(source, config)
        if (type(index) is not ArchiveIndex or index.codec_id != ARCHIVE or index.members != MEMBERS
                or index.state != sha256(raw).digest()):
            raise GameAssetError('snapshot', 'Hou+ launcher snapshot changed.')
        return raw

    def read_member(self, source, index, key, output, config):
        raw = self.captured(source, index, config)
        if key not in BY_KEY:
            raise GameAssetError('member', 'Unknown Hou+ launcher icon.')
        _, start, size = BY_KEY[key]
        if output.write(raw[start:start + size]) != size:
            raise GameAssetError('output', 'Could not write the complete Hou+ icon.')

    def rebuild(self, source, index, replacements, output, config):
        raw = self.captured(source, index, config)
        if sha256(raw).hexdigest() != STOCK:
            raise GameAssetError('edition', 'Rebuild requires the original Hou+ launcher.')
        if not isinstance(replacements, Mapping) or replacements.keys() - BY_KEY.keys() or output.tell() != 0:
            raise GameAssetError('contract', 'Select only known Hou+ icons and a separate empty output.')
        revised = bytearray(raw)
        for key, stream in replacements.items():
            _, start, size = BY_KEY[key]
            previous = stream.tell()
            try:
                stream.seek(0)
                member = stream.read(size + 1)
            finally:
                stream.seek(previous)
            if len(member) != size:
                raise GameAssetError('geometry', 'Hou+ icon components must retain their exact size.')
            revised[start:start + size] = member
        changed = bytes(revised)
        stock_boundary(changed)
        if output.write(changed) != SIZE:
            raise GameAssetError('output', 'Could not write the complete Hou+ launcher.')


def setup(context):
    context.register_archive_codec(HouPlusShell())
    context.register_image_codec(HouPlusIcon())
