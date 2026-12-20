# SPDX-License-Identifier: GPL-3.0-only
"""Six RGB24 faces of one reviewed inline If Found Cubemap."""
from collections.abc import Mapping
from hashlib import sha256
from struct import unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, ImageDocument, ImageFrame
from scriptneko.sdk import decode_png_rgba, encode_rgba_png

from .iffound_native_actors import MAIN
from .iffound_residual_package import IfFoundLocalizedResidualPackage, Residual, Snapshot
from .iffound_actor_facts import CONFIG as SERIALIZED


IMAGE = "vn_unity_container:iffound-rgb-cubemap"
PACKAGE = "vn_unity_container:iffound-locales-scenes-rgb-cubemap"
IMAGE_VARIANT = "iffound-inline-rgb24-cubemap-431-v1"
PACKAGE_VARIANT = "iffound-locales-scenes-rgb-cubemap-v1"
MEMBER = "images/cubemap/431.rgb24"
KEY = "cubemap-431"
EDGE = 256
FACES = tuple(f"face-{index}" for index in range(6))
FACE_BYTES = EDGE * EDGE * 3
PAYLOAD_OFFSET = 96
PAYLOAD_END = PAYLOAD_OFFSET + len(FACES) * FACE_BYTES
NATIVE_BYTES = 1_179_832
METADATA_SHA = "605b42167ce969b9116d7171a442a1921a85ff45d5711b479145684aa0574342"


def check_body(raw):
    if (type(raw) is not bytes or len(raw) != NATIVE_BYTES
            or unpack_from("<I", raw, PAYLOAD_OFFSET - 4) != (len(FACES) * FACE_BYTES,)
            or sha256(raw[:PAYLOAD_OFFSET] + raw[PAYLOAD_END:]).hexdigest() != METADATA_SHA):
        raise GameAssetError("layout", "If Found Cubemap RGB24 metadata differs from the reviewed object")


def spans():
    for i, key in enumerate(FACES):
        first = PAYLOAD_OFFSET + i * FACE_BYTES
        yield key, first, first + FACE_BYTES


class IfFoundRgbCubemap:
    codec_id = IMAGE
    api_version = 1
    version = "1.0.0"
    can_write = True
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {"variant": IMAGE_VARIANT}:
            raise GameAssetError("config", "Select the exact If Found inline RGB24 Cubemap variant")

    def decode(self, raw, config):
        self.validate_config(config)
        check_body(raw)
        frames = []
        for key, start, stop in spans():
            rgb = raw[start:stop]
            rgba = bytearray(EDGE * EDGE * 4)
            for plane in range(3):
                rgba[plane::4] = rgb[plane::3]
            rgba[3::4] = b"\xff" * (EDGE * EDGE)
            frames.append(ImageFrame(key, encode_rgba_png(EDGE, EDGE, bytes(rgba)), EDGE, EDGE))
        return ImageDocument(self.codec_id, raw, tuple(frames))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if (type(document) is not ImageDocument or not isinstance(replacements, Mapping)
                or set(replacements) - set(FACES) or self.decode(document.raw, config) != document):
            raise GameAssetError("snapshot", "If Found Cubemap expects an original document and known face IDs")
        output = bytearray(document.raw)
        for key, start, stop in spans():
            if key not in replacements:
                continue
            width, height, rgba = decode_png_rgba(replacements[key])
            if (width, height) != (EDGE, EDGE) or rgba[3::4].count(255) != EDGE * EDGE:
                raise GameAssetError("geometry", "Cubemap faces must remain opaque 256 × 256 images")
            rgb = bytearray(FACE_BYTES)
            for plane in range(3):
                rgb[plane::3] = rgba[plane::4]
            output[start:stop] = rgb
        return bytes(output) if replacements else document.raw


class IfFoundRgbCubemapPackage(IfFoundLocalizedResidualPackage):
    codec_id = PACKAGE
    variant = PACKAGE_VARIANT

    def snapshot(self, sources, config, context):
        base = super().snapshot(sources, config, context)
        stream = sources[MAIN]
        index = self.serialized.inspect(stream, SERIALIZED)
        matches = [member for member in index.members if member.state.path_id == 431 and member.state.class_id == 89]
        if len(matches) != 1 or matches[0].size != NATIVE_BYTES:
            raise GameAssetError("native", "If Found RGB24 Cubemap is missing or shifted")
        member = matches[0]
        raw = self.serialized.read(stream, index.state.data_offset + member.state.relative_offset, member.size)
        check_body(raw)
        record = Residual(MAIN, member.key, "RGB24Cubemap", raw, sha256(raw).digest())
        image = ArchiveMember(KEY, MEMBER, member.size, record)
        state = Snapshot(base.state.legacy, (*base.state.residual, (KEY, record)))
        return ArchiveIndex(self.codec_id, (*base.members, image), state)

    def object(self, stream, index, member):
        # Only this known object exceeds the one-MiB text-operand limit.
        if member.state.path_id == 431 and member.state.class_id == 89 and member.size == NATIVE_BYTES:
            raw = self.serialized.read(stream, index.state.data_offset + member.state.relative_offset, member.size)
            check_body(raw)
            return raw
        return super().object(stream, index, member)

    def replacement(self, wanted, before):
        if before.kind != "RGB24Cubemap":
            return super().replacement(wanted, before)
        check_body(wanted)
        return wanted
