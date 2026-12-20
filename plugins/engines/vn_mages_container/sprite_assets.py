# SPDX-License-Identifier: GPL-3.0-only
"""Expose the atlas and its opacity layout as one verifiable native asset."""
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from struct import Struct
from types import MappingProxyType

from scriptneko.sdk import ArchiveIndex, ArchiveMember, ImageDocument, RasterImageCodec
from .zlib_archive import MpkZlibArchiveCodec, ZLIB_VARIANT

from .chara_atlas_archive import require, synchronized_layout


WIRE = Struct('<II')
ARCHIVE_CONFIG = {'variant': ZLIB_VARIANT}
IMAGE_CONFIG = {'format': 'png'}
MAX_PAIR_BYTES = 36 * 1024**2
MAX_LAYOUT_BYTES = 4 * 1024**2


def pack(png, layout):
    return WIRE.pack(len(png), len(layout)) + png + layout


def unpack(raw):
    require(type(raw) is bytes and WIRE.size < len(raw) <= MAX_PAIR_BYTES, 'Sprite pair size exceeds its bounds')
    png_size, layout_size = WIRE.unpack_from(raw)
    boundary = WIRE.size + png_size
    require(0 < png_size and 8 <= layout_size <= MAX_LAYOUT_BYTES and boundary + layout_size == len(raw),
            'Sprite pair has inconsistent file lengths')
    return raw[WIRE.size:boundary], raw[boundary:]


@dataclass(frozen=True)
class Pair:
    atlas: ArchiveMember
    layout: ArchiveMember


class SpriteArchive:
    api_version = 1
    batch_read_api_version = 1
    codec_id = 'vn_mages_container:cc-sprite-atlas-pairs'
    version = '1.0.0'
    can_write = True

    def __init__(self, cancellation=None):
        self.mpk = MpkZlibArchiveCodec(cancellation)

    def validate_config(self, config):
        require(dict(config) == {'variant': 'chaos-child-steam-sprite-pairs-v1'}, 'Unexpected sprite archive variant')

    def inspect(self, source, config):
        self.validate_config(config)
        stock = self.mpk.inspect(source, ARCHIVE_CONFIG)
        members = {row.name.casefold(): row for row in stock.members}
        require(len(members) == len(stock.members) == 1252, 'Unexpected CHAOS;CHILD sprite archive directory')
        pairs = {}
        for atlas in (row for row in stock.members if row.name.casefold().endswith('.png')):
            layout = members.get(atlas.name[:-4].casefold() + '_.lay')
            require(layout is not None and WIRE.size + atlas.size + layout.size <= MAX_PAIR_BYTES,
                    'Original PNG lacks a bounded sprite layout companion')
            pairs[atlas.key] = Pair(atlas, layout)
        require(len(pairs) == 626 and len({pair.layout.key for pair in pairs.values()}) == 626,
                'Stock atlas pairs fail the complete directory binding')
        logical = tuple(ArchiveMember(key, pair.atlas.name, WIRE.size + pair.atlas.size + pair.layout.size)
                        for key, pair in pairs.items())
        return ArchiveIndex(self.codec_id, logical, (stock, MappingProxyType(pairs)))

    def _checked(self, source, index, config):
        current = self.inspect(source, config)
        require(index.codec_id == self.codec_id and index.members == current.members and index.state == current.state,
                'Sprite pairs no longer match the original archive')
        return current.state

    def _read_pair(self, source, index, pair):
        raw = []
        for member in (pair.atlas, pair.layout):
            with BytesIO() as native:
                self.mpk.read_member(source, index, member.key, native, ARCHIVE_CONFIG)
                raw.append(native.getvalue())
        return tuple(raw)

    def read_member(self, source, index, member_key, output, config):
        native, pairs = self._checked(source, index, config)
        self._write_pair(source, native, pairs[member_key], output)

    def _write_pair(self, source, native, pair, output):
        output.write(WIRE.pack(pair.atlas.size, pair.layout.size))
        for member in (pair.atlas, pair.layout):
            entry = native.state.by_key[member.key]
            for block in self.mpk._plain_blocks(source, entry):
                output.write(block)

    def _source_digest(self, source):
        value = sha256()
        source.seek(0)
        while block := source.read(1024**2):
            self.mpk.cancellation.check()
            value.update(block)
        return value.digest()

    def read_members(self, source, index, keys, open_output, config):
        native, pairs = self._checked(source, index, config)
        original = self._source_digest(source)
        require(all(key in pairs for key in keys) and len(set(keys)) == len(keys), 'Invalid sprite batch selection')
        for key in keys:
            self.mpk.cancellation.check()
            with open_output(key) as writer:
                self._write_pair(source, native, pairs[key], writer)
        self._checked(source, index, config)
        require(self._source_digest(source) == original, 'Sprite archive changed during batch export')

    def rebuild(self, source, index, replacements, output, config):
        native, pairs = self._checked(source, index, config)
        changes = {}
        for key, stream in replacements.items():
            self.mpk.cancellation.check()
            encoded = bytearray()
            while chunk := stream.read(1024**2):
                self.mpk.cancellation.check()
                require(len(encoded) + len(chunk) <= MAX_PAIR_BYTES, 'Sprite pair exceeds its export budget')
                encoded.extend(chunk)
            edited_atlas, edited_layout = unpack(bytes(encoded))
            pair = pairs[key]
            atlas, layout = self._read_pair(source, native, pair)
            require(synchronized_layout(layout, BytesIO(atlas), BytesIO(edited_atlas)) == edited_layout,
                    'Sprite edit cannot replace geometry or write unrelated opacity flags')
            changes[pair.atlas.key] = BytesIO(edited_atlas)
            if layout != edited_layout:
                changes[pair.layout.key] = BytesIO(edited_layout)
        self.mpk.rebuild(source, native, changes, output, ARCHIVE_CONFIG)


class SpriteImage:
    api_version = 1
    codec_id = 'vn_mages_container:cc-sprite-png-with-opacity'
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    def __init__(self):
        self.png = RasterImageCodec(self.codec_id)

    def validate_config(self, config):
        require(dict(config) == {'variant': 'cc-sprite-opacity-v1'}, 'Unexpected sprite image variant')

    def decode(self, raw, config):
        self.validate_config(config)
        png, _ = unpack(raw)
        document = self.png.decode(png, IMAGE_CONFIG)
        return ImageDocument(self.codec_id, raw, document.frames)

    def encode(self, image, replacements, config):
        self.validate_config(config)
        require(type(image) is ImageDocument and image.codec_id == self.codec_id,
                'Expected a native sprite image workspace')
        png, layout = unpack(image.raw)
        document = self.png.decode(png, IMAGE_CONFIG)
        require(document.frames == image.frames, 'Sprite preview differs from its native atlas')
        edit = self.png.encode(document, replacements, IMAGE_CONFIG)
        if edit == png:
            return image.raw
        flags = synchronized_layout(layout, BytesIO(png), BytesIO(edit))
        return pack(edit, flags)
