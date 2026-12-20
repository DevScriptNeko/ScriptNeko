# SPDX-License-Identifier: GPL-3.0-only
"""Edit the fixed unsigned Windows LUNARiA texture resource in place."""

from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
from struct import pack_into, unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember

from .archive import LucaPakCodec, _empty_output, _fail, _length, _write
from .checksum import XXH64
from .cz import CzImageCodec, _Native
from .loopers_pak import HASH_IMAGE_CONFIG, LoopersPak


ARCHIVE_ID = "vn_luca:lunaria-fixed-windows-boot-pak"
IMAGE_ID = "vn_luca:lunaria-boot-rgba-cz0"
ARCHIVE_CONFIG = {"variant": "lunaria-exact-unsigned-windows-pe-resource-v1"}
IMAGE_CONFIG = {"variant": "lunaria-boot-cz0-rgba512-v1"}
PE_SIZE = 15608392
RESOURCE_START = 9073216
RESOURCE_SIZE = 6277120
OUTSIDE_SHA = "1a30de545103b6cbc8705359e84c5400d3d553b42c35d27db9b8110bfa0178c2"
IMMUTABLE_PAK_SHA = "4d6a3340d8fcc707ae30b9d4bef679588fe226366937558b10920a2f984252ce"
BOOT_HEADER = 512


class LunariaBootRgba(CzImageCodec):
    codec_id = IMAGE_ID

    @staticmethod
    def variant(config):
        if not isinstance(config, Mapping) or dict(config) != IMAGE_CONFIG:
            _fail("config", "Choose the exact LUNARiA boot image format")
        return IMAGE_CONFIG["variant"]

    def _parse(self, raw, variant):
        self.check()
        if type(raw) is not bytes or len(raw) <= BOOT_HEADER:
            _fail("bounds", "LUNARiA boot image is incomplete")
        magic, header, width, height, depth = unpack_from("<4sIHHH", raw)
        if (magic != b"CZ0\0" or header != BOOT_HEADER or depth != 32
                or not 0 < width <= 1792 or not 0 < height <= 256
                or len(raw) != header + width * height * 4):
            _fail("variant", "LUNARiA boot image differs from the confirmed RGBA layout")
        return _Native(0, width, height, depth, depth, raw[:header], b"", raw[header:])


class LunariaBootArchive(LucaPakCodec):
    codec_id = ARCHIVE_ID
    version = "1.0.0"
    batch_read_api_version = 1

    def __init__(self, cancellation=None):
        super().__init__(cancellation)
        self.native = LoopersPak(cancellation)
        self.image = LunariaBootRgba(cancellation)

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != ARCHIVE_CONFIG:
            _fail("config", "Choose the exact LUNARiA Windows boot resource")

    def _qualified(self, source, config):
        self.validate_config(config)
        if _length(source) != PE_SIZE:
            _fail("extent", "LUNARiA launcher differs from the confirmed edition")
        raw = self._read(source, 0, PE_SIZE)
        end = RESOURCE_START + RESOURCE_SIZE
        if sha256(raw[:RESOURCE_START] + raw[end:]).hexdigest() != OUTSIDE_SHA:
            _fail("source_fingerprint", "LUNARiA has changed outside the editable boot resource")
        carrier = raw[RESOURCE_START:end]
        native_file = BytesIO(carrier)
        native = self.native.inspect(native_file, HASH_IMAGE_CONFIG)
        if len(native.members) != 14 or native.state.checksum_at != 304:
            _fail("variant", "LUNARiA launcher has a different texture resource directory")
        immutable = bytearray(carrier)
        checksum = native.state.checksum_at
        immutable[checksum:checksum + 8 * len(native.members)] = bytes(8 * len(native.members))
        for item in native.members:
            self._check()
            data = carrier[item.state.offset:item.state.offset + item.size]
            self.native.verify_member(native, item, data)
            self.image._parse(data, IMAGE_CONFIG["variant"])
            start = item.state.offset + BOOT_HEADER
            immutable[start:item.state.offset + item.size] = bytes(item.size - BOOT_HEADER)
        if sha256(immutable).hexdigest() != IMMUTABLE_PAK_SHA:
            _fail("structure", "LUNARiA changed a header, member location, or resource gap")
        return raw, native

    def inspect(self, source, config):
        raw, native = self._qualified(source, config)
        members = tuple(ArchiveMember(item.key, item.name, item.size, item.state) for item in native.members)
        return ArchiveIndex(self.codec_id, members, sha256(raw).digest())

    def _snapshot(self, source, index, config):
        raw, native = self._qualified(source, config)
        if (type(index) is not ArchiveIndex or index.codec_id != self.codec_id
                or type(index.state) is not bytes or index.state != sha256(raw).digest()
                or index.members != native.members):
            _fail("snapshot", "LUNARiA boot resource differs from the inspected snapshot")
        return raw, native

    def read_member(self, source, index, key, output, config):
        _empty_output(source, output)
        raw, native = self._snapshot(source, index, config)
        member = native.member(key)
        at = RESOURCE_START + member.state.offset
        _write(output, raw[at:at + member.size])

    def read_members(self, source, index, keys, open_output, config):
        raw, native = self._snapshot(source, index, config)
        if (type(keys) is not tuple or len(keys) > len(native.members)
                or any(type(key) is not str for key in keys) or len(set(keys)) != len(keys)):
            _fail("members", "Select distinct LUNARiA boot image members")
        for key in keys:
            self._check()
            member = native.member(key)
            at = RESOURCE_START + member.state.offset
            with open_output(key) as output:
                _empty_output(source, output)
                _write(output, raw[at:at + member.size])

    def rebuild(self, source, index, replacements, output, config):
        _empty_output(source, output)
        raw, native = self._snapshot(source, index, config)
        if not isinstance(replacements, Mapping) or len(replacements) > len(native.members):
            _fail("members", "Use only qualified LUNARiA boot image members")
        edited = bytearray(raw)
        for key, replacement in replacements.items():
            member = native.member(key)
            if _length(replacement) != member.size:
                _fail("extent", "LUNARiA boot image must retain its native byte length")
            replacement = self._read(replacement, 0, member.size)
            at = RESOURCE_START + member.state.offset
            if replacement[:BOOT_HEADER] != raw[at:at + BOOT_HEADER]:
                _fail("variant", "LUNARiA boot image geometry and metadata must be preserved")
            edited[at:at + member.size] = replacement
            checksum = XXH64()
            checksum.update(replacement)
            position = RESOURCE_START + native.state.checksum_at + 8 * member.state.ordinal
            pack_into("<Q", edited, position, checksum.intdigest())
        result = bytes(edited)
        stream = BytesIO(result)
        self._qualified(stream, config)
        for block in self._blocks(stream, 0, len(result)):
            _write(output, block)
