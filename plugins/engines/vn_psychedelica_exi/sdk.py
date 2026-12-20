"""Isolated SDK candidates for the witnessed Black Butterfly EXI PCK/BGRA variant."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import struct

from scriptneko.sdk import (ArchiveIndex, ArchiveMember, GameAssetError,
                            ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png)

from .codec import tex_header

ARCHIVE_CONFIG = {"variant": "black-exi-native-root-le20-v1"}
ASHEN_ARCHIVE_CONFIG = {"variant": "ashen-exi-native-root-le20-v1"}
IMAGE_CONFIG = {"variant": "black-exi-sigless-raw-bgra-v1"}


def fail(code, message):
    raise GameAssetError(code, message)


@dataclass(frozen=True)
class Snapshot:
    raw: bytes
    pack: int
    entries: tuple[tuple[str, int, int], ...]


def parse(raw: bytes, config) -> Snapshot:
    if type(raw) is not bytes or not 56 <= len(raw) <= 16 * 1024 * 1024:
        fail("limit", "EXI archive exceeds bounded variant")
    if raw[:20] != b"Filename" + b" " * 12:
        fail("variant", "Expected plain LE20 Filename")
    end = struct.unpack_from("<I", raw, 20)[0]
    pack = (end + 7) & ~7
    if not 24 < end <= pack < len(raw) - 28 or raw[pack:pack + 20] != b"Pack" + b" " * 16:
        fail("bounds", "Invalid Filename/Pack sections")
    pack_size, count = struct.unpack_from("<II", raw, pack + 20)
    base = (pack + pack_size + 7) & ~7
    expected_count, exi_name = ((22, "kp.exi") if dict(config) == ARCHIVE_CONFIG
                                else (24, "psy2.exi"))
    if count != expected_count or pack_size != 28 + 8 * count or base > len(raw) or 24 + 4 * count > end:
        fail("variant", "Expected installed EXI index")
    entries = []
    spans = []
    for ordinal in range(count):
        pointer = 24 + struct.unpack_from("<I", raw, 24 + 4 * ordinal)[0]
        if not 24 + 4 * count <= pointer < end:
            fail("bounds", "Name pointer outside index")
        stop = raw.find(b"\0", pointer, end)
        if stop < 0:
            fail("encoding", "Missing name terminator")
        name = raw[pointer:stop].decode("utf8")
        if ordinal < count - 1:
            if not (name.startswith("\\") and name.endswith(".tex") and name.count("\\") == 1 and "/" not in name and ".." not in name):
                fail("variant", "Unexpected native root texture name")
            projected = f"__native_root__/member-{ordinal:06d}/{name[1:]}"
        else:
            if name != exi_name:
                fail("variant", "Expected passthrough EXI2 member")
            projected = name
        offset, size = struct.unpack_from("<II", raw, pack + 28 + 8 * ordinal)
        if offset < base or size > 8 * 1024 * 1024 or offset + size > len(raw):
            fail("bounds", "Invalid member extent")
        if ordinal < count - 1:
            tex_header(raw[offset:offset + size])
        elif raw[offset:offset + 4] != b"FORM" or raw[offset + 8:offset + 12] != b"EXI2":
            fail("variant", "Expected native EXI2 metadata")
        entries.append((projected, offset, size))
        spans.append((offset, offset + size))
    if any(a[1] > b[0] for a, b in zip(sorted(spans), sorted(spans)[1:])):
        fail("overlap", "Native member extents overlap")
    return Snapshot(raw, pack, tuple(entries))


class ExiArchiveCodec:
    api_version = 1
    codec_id = "vn_psychedelica_exi:pck"
    version = "1.0.0"
    can_write = True

    @staticmethod
    def validate_config(config):
        if dict(config) not in (ARCHIVE_CONFIG, ASHEN_ARCHIVE_CONFIG):
            fail("config", "Select installed EXI PCK variant")

    def inspect(self, source, config):
        self.validate_config(config)
        pos = source.tell()
        source.seek(0)
        raw = source.read()
        source.seek(pos)
        state = parse(raw, config)
        members = tuple(ArchiveMember(f"member-{i:06d}", name, size) for i, (name, _, size) in enumerate(state.entries))
        return ArchiveIndex(self.codec_id, members, state)

    def _state(self, source, index, config):
        self.validate_config(config)
        if type(index) is not ArchiveIndex or index.codec_id != self.codec_id or type(index.state) is not Snapshot:
            fail("snapshot", "Expected EXI archive snapshot")
        source.seek(0)
        raw = source.read()
        if raw != index.state.raw or parse(raw, config) != index.state:
            fail("conflict", "Native EXI archive changed")
        return index.state

    @staticmethod
    def _ordinal(key, state):
        if type(key) is not str or not key.startswith("member-") or not key[7:].isdigit():
            fail("unknown_member", "Missing EXI member ordinal")
        ordinal = int(key[7:])
        if ordinal >= len(state.entries):
            fail("unknown_member", "EXI member ordinal out of range")
        return ordinal

    def read_member(self, source, index, key, output, config):
        state = self._state(source, index, config)
        ordinal = self._ordinal(key, state)
        _, offset, size = state.entries[ordinal]
        if output.tell() != 0:
            fail("stream", "Expected empty output")
        output.write(state.raw[offset:offset + size])

    def rebuild(self, source, index, replacements, output, config):
        state = self._state(source, index, config)
        if not isinstance(replacements, Mapping) or output.tell() != 0:
            fail("contract", "Expected replacement mapping and empty output")
        plans = {}
        for key, stream in replacements.items():
            ordinal = self._ordinal(key, state)
            stream.seek(0)
            data = stream.read()
            if type(data) is not bytes:
                fail("contract", "Expected native replacement bytes")
            if ordinal < len(state.entries) - 1:
                tex_header(data)
            elif data != state.raw[state.entries[-1][1]:state.entries[-1][1] + state.entries[-1][2]]:
                fail("passthrough", "EXI2 metadata editing is not qualified")
            old_offset, old_size = state.entries[ordinal][1:]
            if data != state.raw[old_offset:old_offset + old_size]:
                plans[ordinal] = data
        if not plans:
            output.write(state.raw)
            return
        metadata = bytearray(state.raw[:state.entries[0][1]])
        result = bytearray(state.raw)
        for ordinal, data in sorted(plans.items()):
            result.extend(b"\0" * ((-len(result)) & 7))
            offset = len(result)
            result.extend(data)
            struct.pack_into("<II", metadata, state.pack + 28 + 8 * ordinal, offset, len(data))
        result[:len(metadata)] = metadata
        rebuilt = bytes(result)
        fresh = parse(rebuilt, config)
        if [x[0] for x in fresh.entries] != [x[0] for x in state.entries]:
            fail("contract", "Native projected names changed")
        output.write(rebuilt)


class ExiRawTexture:
    api_version = 1
    codec_id = "vn_psychedelica_exi:raw-bgra"
    version = "1.0.0"
    can_write = True

    @staticmethod
    def validate_config(config):
        if dict(config) != IMAGE_CONFIG:
            fail("config", "Select exact EXI raw BGRA variant")

    def decode(self, raw, config):
        self.validate_config(config)
        width, height = tex_header(raw)
        bgra = raw[16:]
        rgba = bytearray(bgra)
        rgba[0::4], rgba[2::4] = bgra[2::4], bgra[0::4]
        png = encode_rgba_png(width, height, bytes(rgba))
        return ImageDocument(self.codec_id, raw, (ImageFrame("sheet", png, width, height),), state=sha256(raw).digest())

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or document.codec_id != self.codec_id or not isinstance(replacements, Mapping):
            fail("snapshot", "Expected EXI image document")
        raw = document.raw
        if document.state != sha256(raw).digest() or len(document.frames) != 1:
            fail("snapshot", "EXI image snapshot changed")
        width, height = tex_header(raw)
        if set(replacements) - {"sheet"}:
            fail("unknown_frame", "Expected only the sheet frame")
        if not replacements:
            return raw
        w, h, rgba = decode_png_rgba(replacements["sheet"])
        if (w, h) != (width, height):
            fail("dimensions", "EXI texture geometry must stay fixed")
        bgra = bytearray(rgba)
        bgra[0::4], bgra[2::4] = rgba[2::4], rgba[0::4]
        encoded = raw[:16] + bytes(bgra)
        tex_header(encoded)
        return encoded
