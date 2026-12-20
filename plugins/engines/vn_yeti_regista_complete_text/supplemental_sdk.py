# SPDX-License-Identifier: GPL-3.0-only
"""Optional extra Root Double PC text, limited to validated English stock."""
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
import re
from struct import pack_into, unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit

from . import sn_compact, sn_text
from .sdk_candidate import ArchiveSnapshot, RootDoubleArchive, read, size, write

OWNER = 'profile_root_double_extra_text'
ENGINE = 'vn_yeti_regista_extra_text'
PROFILE = f'{OWNER}:windows-steam-438130-en-extra-text'
ARCHIVE = f'{ENGINE}:root-double-extra-sn'
TEXT = f'{ENGINE}:root-double-extra-scene'
VERSION = '1.0.0'
FIELD_COUNTS = {'45': 45, '47': 172, '85': 113}
DOCUMENT_COUNT = 89
SETTINGS = {'variant': 'root-double-1035581-extra-text-v1'}
EXTRA = re.compile(rb'([\x47\x85])\xff\xff(.{2})(.{4})', re.S)
FOLLOWING = {0x47: {b'\x2d\x08', b'\x4a\xff'},
             0x85: {b'\x0d\x97', b'\x2d\x08', b'\x45\xff', b'\x4a\xff', b'\x6a\xff'}}


def config(value, error):
    if not isinstance(value, Mapping) or value != SETTINGS:
        raise error('config', 'Select exact Root Double supplemental English for Steam build 1035581')


@dataclass(frozen=True)
class Field:
    kind: str
    reference: int
    text: str
    encoding: str

    @property
    def key(self):
        return f'{self.kind}-{self.reference:08x}'


def fields(scene):
    base, _ = sn_text.analysis(scene)
    if not base:
        return ()
    start, = unpack_from('<I', scene)
    stop = min(field.start for field in base)
    occupied = {field.start for field in base}
    result = []
    for match in EXTRA.finditer(scene, start, stop):
        opcode = match[1][0]
        if scene[match.end():match.end() + 2] not in FOLLOWING[opcode]:
            continue
        pointer = int.from_bytes(match[3], 'little')
        try:
            end = sn_text.string_boundary(scene, pointer, match.end())
            text = scene[pointer:end].decode('ascii')
        except ValueError:
            continue
        if text.isprintable() and pointer not in occupied:
            result.append(Field(f'{opcode:02x}', match.start(3), text, 'ascii'))
    for match in sn_text.RAW_MESSAGE.finditer(scene, start, stop):
        if not scene.startswith(tuple(sn_text.ENDINGS), match.end()):
            continue
        pointer = int.from_bytes(match[2], 'little')
        end = sn_text.string_boundary(scene, pointer, match.end())
        native = scene[pointer:end]
        if native.isascii():
            continue
        text = native.decode('cp932')
        sn_text.require(text.isprintable() and text.encode('cp932') == native and pointer not in occupied,
                        'Unknown supplemental Root Double punctuation')
        result.append(Field('45', match.start(2), text, 'cp932'))
    return tuple(sorted(result, key=lambda field: field.reference))


def punctuation(text):
    return tuple(character for character in text if not character.isascii())


def patch(scene, known, translations):
    sn_text.require(translations.keys() <= {item.key for item in known}, 'Unknown supplemental field')
    revised = bytearray(scene)
    for item in known:
        target = translations.get(item.key, item.text)
        if target == item.text:
            continue
        sn_text.require(type(target) is str and target.isprintable() and bool(target.strip()) and len(target) <= 2000,
                        'Expected nonempty printable supplemental text')
        sn_text.require(sn_text.protected(target) == sn_text.protected(item.text)
                        and punctuation(target) == punctuation(item.text), 'Keep every native control and stock punctuation')
        pack_into('<I', revised, item.reference, len(revised))
        revised.extend(target.encode(item.encoding) + b'\0')
    growth = len(revised) - len(scene)
    if not growth:
        return scene
    revised.extend(bytes((-growth) % sn_compact.WINDOW))
    data = bytes(revised)
    expected = [(item.key, translations.get(item.key, item.text)) for item in known]
    sn_text.require([(item.key, item.text) for item in fields(data)] == expected
                    and sn_text.analysis(scene) == sn_text.analysis(data), 'A supplemental edit affected another field')
    return data


class RootDoubleExtraScene:
    api_version = 1
    format_id = TEXT
    version = VERSION

    def validate_config(self, value):
        config(value, FormatError)

    def parse(self, raw, value):
        self.validate_config(value)
        try:
            units = tuple(Unit(item.key, item.text, order=order) for order, item in enumerate(fields(raw)))
        except ValueError as error:
            raise FormatError('scene', 'Invalid supplemental Root Double scenario') from error
        return Document(TEXT, raw, units, sn_text.digest(raw))

    def render(self, document, translations, value):
        self.validate_config(value)
        if type(document) is not Document or not isinstance(translations, Mapping):
            raise FormatError('snapshot', 'Expected the original scene and a translation mapping')
        fresh = self.parse(document.raw, value)
        if document != fresh or document.state != fresh.state:
            raise FormatError('snapshot', 'Supplemental Root Double scene changed after opening')
        try:
            return patch(document.raw, fields(document.raw), translations)
        except ValueError as error:
            raise FormatError('text', str(error)) from error


class RootDoubleExtraArchive(RootDoubleArchive):
    version = VERSION
    codec_id = ARCHIVE

    def validate_config(self, value):
        config(value, GameAssetError)

    def inspect(self, source, value):
        self.validate_config(value)
        stock = self.read_stock(source)
        try:
            group = sn_text.scenes(sn_text.lzss.unpack(stock))
            members = []
            counts = Counter()
            for number, scene in enumerate(group[:-1]):
                self.cancellation.check()
                extra = fields(scene)
                counts.update(item.kind for item in extra)
                if extra:
                    members.append(ArchiveMember(f'{number:03d}', f'extra/{number:03d}.rds', len(scene)))
        except ValueError as error:
            raise GameAssetError('scene', 'Invalid supplemental Root Double scenario archive') from error
        if counts != FIELD_COUNTS or len(members) != DOCUMENT_COUNT:
            raise GameAssetError('stock', 'Unexpected Root Double supplemental scenario layout')
        return ArchiveIndex(ARCHIVE, tuple(members), ArchiveSnapshot(group, sn_text.digest(stock)))

    def snapshot(self, source, index, value):
        self.validate_config(value)
        if type(index) is not ArchiveIndex or index.codec_id != ARCHIVE or type(index.state) is not ArchiveSnapshot:
            raise GameAssetError('snapshot', 'Expected indexed supplemental Root Double archive')
        raw = self.read_stock(source)
        if sn_text.digest(raw) != index.state.packed_digest:
            raise GameAssetError('snapshot', 'Supplemental Root Double source changed after indexing')
        return raw, index.state.group

    def rebuild(self, source, index, replacements, output, value):
        raw, original = self.snapshot(source, index, value)
        if not isinstance(replacements, Mapping) or replacements.keys() - {member.key for member in index.members}:
            raise GameAssetError('member', 'Unknown supplemental Root Double replacement member')
        revised = list(original)
        try:
            for key, stream in replacements.items():
                self.cancellation.check()
                extent = size(stream)
                sn_text.require(0 < extent <= sn_text.MAX_MEMBER, 'Unsupported supplemental Root Double scene extent')
                target = read(stream, 0, extent)
                number = int(key)
                before = fields(original[number])
                after = fields(target)
                sn_text.require([f.key for f in before] == [f.key for f in after], 'Supplemental field keys changed')
                values = {item.key: item.text for item in after}
                sn_text.require(patch(original[number], before, values) == target, 'Unexpected supplemental scene changes')
                revised[number] = target
            result = sn_compact.pack_preserving(raw, original, revised)[0] if revised != list(original) else raw
        except ValueError as error:
            raise GameAssetError('scene', 'Invalid supplemental Root Double rebuilt scene') from error
        write(output, result)
